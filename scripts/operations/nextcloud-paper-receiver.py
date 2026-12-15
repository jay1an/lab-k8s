"""01 receiver. One timer writer, no access to the legacy shared submission folder."""
from datetime import datetime,timezone
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

bridge=runpy.run_path(str(Path(__file__).with_name('nextcloud-paper-bridge.py')))
check=bridge['require']
nas=Path('/mnt/nas/research-archive')
root=nas/'nextcloud-data/lab_papers'
home=nas/'manifests/lab-papers-v1'


def directory(p):
    check(p.parent.resolve(strict=True)==p.parent)
    p.mkdir(mode=0o700,exist_ok=True)
    check(p.resolve(strict=True)==p and p.is_dir() and p.stat().st_uid==os.getuid())
    return p


def layout(store):
    directory(store)
    for sub in ('by-year','receipts','events','staging'):
        directory(store/sub)


def save(path,obj):
    data=json.dumps(obj,ensure_ascii=False,sort_keys=True).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        t=Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(t,path)
    finally:
        t.unlink(missing_ok=True)


def archive(source,store,sid):
    m,_,_,_=bridge['inputs'](source,sid)
    year='%04d'%m['year']
    name='paper-'+sid
    dest=directory(store/'by-year'/year)/name
    event=store/'events'/(sid+'.json')
    proof=store/'receipts'/(sid+'.json')
    all_matches=list((store/'by-year').glob('*/'+name))
    check(not all_matches or all_matches==[dest])
    if not os.path.lexists(dest):
        # An existing event proves this was already archived. Never recreate a missing final.
        check(not os.path.lexists(event) and not os.path.lexists(proof))
        with tempfile.TemporaryDirectory(dir=store/'staging') as d:
            batch=bridge['prepare'](source,sid,Path(d))
            rows=[]
            for p in sorted(batch.iterdir()):
                sha,size=bridge['digest'](p)
                rows.append(dict(path=p.name,size=size,sha256=sha))
            now=datetime.now(timezone.utc).isoformat(timespec='seconds')
            total=sum(x['size'] for x in rows)
            save(batch/'_归档元数据.json',dict(file_count=len(rows),total_bytes=total,files=rows,generated_at=now))
            with (batch/'_归档清单.txt').open('x') as f:
                f.write(''.join(x['sha256']+'  '+x['path']+'\n' for x in rows))
            for item in batch.iterdir():
                item.chmod(0o440)
            check(not os.path.lexists(dest))
            batch.rename(dest)
    check(dest.resolve(strict=True)==dest and dest.is_dir())
    dest.chmod(0o550)
    info=json.loads(bridge['read'](dest/'_归档元数据.json'))
    record=dict(event='archive',name=name,year=year,files=info['file_count'],
                bytes=info['total_bytes'],archived_at=info['generated_at'])
    check(bridge['read'](dest/'_归档清单.txt').decode()==
          ''.join(x['sha256']+'  '+x['path']+'\n' for x in info['files']))
    result=bridge['receipt'](source,sid,store/'by-year',record)
    if not os.path.lexists(event):
        save(event,record)
    check(json.loads(bridge['read'](event))==record)
    if not os.path.lexists(proof):
        save(proof,result)
    check(json.loads(bridge['read'](proof,16384))==result)


def cycle(source,store,audit=False):
    layout(store)
    done=bad=0
    if not (source/'papers').exists():
        check(not any((store/'events').iterdir()))
        return
    check((source/'papers').resolve(strict=True)==source/'papers')
    ids={p.stem for p in (source/'papers').glob('*.json')}|{p.stem for p in (store/'events').glob('*.json')}
    ids.update(p.stem for p in (store/'receipts').glob('*.json'))
    for sid in sorted(ids):
        if not re.fullmatch('[0-9a-f]{24}',sid):
            bad+=1
            continue
        proof=store/'receipts'/(sid+'.json')
        try:
            p=json.loads(bridge['read'](source/'papers'/(sid+'.json')))
            if p['state']=='PENDING':
                check(not proof.exists() and not (store/'events'/(sid+'.json')).exists())
                continue
            if not audit and proof.exists() and (store/'events'/(sid+'.json')).exists():
                continue
            archive(source,store,sid)
            done+=1
        except Exception:
            # A receipt is a derived view. Keep failed evidence outside the app mount.
            if os.path.lexists(proof):
                with tempfile.TemporaryDirectory(dir=store/'staging') as tmp:
                    target=store/'staging'/('unverified-'+Path(tmp).name+'-'+sid)
                    proof.rename(target)
            bad+=1
    print('Verified batches',done,'unresolved',bad,flush=True)
    check(bad==0)


def main():
    check(os.getuid()==99 and os.uname().nodename=='lab-control-01')
    os.umask(0o077)
    check(subprocess.check_output(['findmnt','-n','-T',str(nas),'-o','SOURCE,FSTYPE']).split()==
          [b'192.168.1.201:/nas',b'nfs4'])
    check((nas/'nextcloud-data/.ncdata').is_file() or (nas/'nextcloud-data/.ocdata').is_file())
    layout(home)
    if sys.argv[1:]==['--prepare']:
        return
    check(sys.argv[1:] in (['--cycle'],['--audit']))
    with os.fdopen(os.open(home/'lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600),'w') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        cycle(root,home,sys.argv[1]=='--audit')


if __name__=='__main__':
    main()
