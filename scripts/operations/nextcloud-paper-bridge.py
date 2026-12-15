"""Archive contract adapter. No daemon or live paths. Caller owns private staging and log selection."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat


def require(ok):
    if not ok:
        raise ValueError('unverified archive handoff')


def read(path,limit=1024*1024):
    require(path.resolve(strict=True)==path and stat.S_ISREG(path.lstat().st_mode))
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and 0<s.st_size<=limit)
        data=f.read(limit+1)
        require(len(data)==s.st_size)
        return data


def digest(path,dest=None):
    require(path.resolve(strict=True)==path and stat.S_ISREG(path.lstat().st_mode))
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_nlink==1)
        h=hashlib.sha256()
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
            if dest is not None:
                dest.write(chunk)
        require(f.tell()==s.st_size and os.fstat(f.fileno()).st_mtime_ns==s.st_mtime_ns)
        return h.hexdigest(),s.st_size


def inputs(root,sid):
    require(re.fullmatch('[a-f0-9]{24}',sid))
    meta=json.loads(read(root/'papers'/(sid+'.json')))
    batch=root/'archive-receive'/sid
    raw=read(batch/'MANIFEST.json')
    m=json.loads(raw)
    require(meta['id']==m['submission_id']==meta['batch_dir']==sid and
            meta['state']==m['state']=='QUEUED_FOR_WATCHER' and m['immutable_submission'] is False)
    for k in ('owner_id','archived_by','title','body','doi','publication','year'):
        require(meta.get(k,'')==m[k])
    year=m['year']
    # The private receiver uses the submitted publication year directly.
    require(type(year) is int and 1<=year<=datetime.now(timezone.utc).year)
    for k in ('owner_id','archived_by','title'):
        require(isinstance(m[k],str) and m[k].strip())
    name=meta['attachment']
    require(name not in ('','.','..','MANIFEST.json') and Path(name).name==name and '\\' not in name)
    require(m['files']==[{'name':name,'sha256':meta['sha256']}] and
            re.fullmatch('[a-f0-9]{64}',meta['sha256']) and type(meta['bytes']) is int and meta['bytes']>0)
    require({p.name for p in batch.iterdir()}=={'MANIFEST.json',name})
    expected=(meta['sha256'],meta['bytes'])
    require(digest(root/'files'/sid/name)==expected)
    fields={'标题':m['title'],'年份':str(year),'刊物':m['publication'],'DOI':m['doi']}
    lines=[]
    for k,v in fields.items():
        require(isinstance(v,str))
        v=' '.join(v.split())
        if v:
            # Keep generated CSV values and the watcher's one-key-per-line parser unambiguous.
            if v[0] in '=+-@':
                v="'"+v
            lines.append(k+'：'+v)
    return m,batch/name,expected,{'论文信息.txt':('\n'.join(lines)+'\n').encode(),'MANIFEST.json':raw}


def prepare(root,sid,private):
    m,src,expected,docs=inputs(root,sid)
    require(private.resolve(strict=True)==private and private.is_dir())
    folder=private/('paper-'+sid)
    folder.mkdir(mode=0o700)
    for name,data in docs.items():
        with (folder/name).open('xb') as f:
            f.write(data)
    # A student's filename must never be parsed as a watcher instruction.
    with (folder/'attachment').open('xb') as f:
        require(digest(src,f)==expected)
    return folder


def receipt(root,sid,archive,event):
    m,src,expected,docs=inputs(root,sid)
    require(digest(src)==expected)
    name='paper-'+sid
    year=m['year']
    require(event['event']=='archive' and event['name']==name and event['year']==f'{year:04d}')
    folder=archive/f'{year:04d}'/name
    require(folder.resolve(strict=True)==folder and folder.is_dir())
    require({p.name for p in folder.iterdir()}==set(docs)|{'attachment','_归档清单.txt','_归档元数据.json'})
    read(folder/'_归档清单.txt')
    proof=json.loads(read(folder/'_归档元数据.json'))
    entries={'attachment':expected}
    for key,data in docs.items():
        require(read(folder/key)==data)
        entries[key]=(hashlib.sha256(data).hexdigest(),len(data))
    require(digest(folder/'attachment')==expected)
    require(proof['file_count']==event['files']==len(entries)==len(proof['files']) and
            event['bytes']==proof['total_bytes']==sum(size for _,size in entries.values()))
    require({item['path']:(item['sha256'],item['size']) for item in proof['files']}==entries)
    instant=datetime.fromisoformat(event['archived_at'])
    require(instant.utcoffset() is not None and instant<=datetime.now(timezone.utc))
    return dict(version=1,state='ARCHIVED',submission_id=sid,owner_id=m['owner_id'],year=year,
                sha256=expected[0],archived_at=instant.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
