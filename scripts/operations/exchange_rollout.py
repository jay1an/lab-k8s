"""Promote the two pinned R42 sources with R50 mounts for enrolled owners only."""
import difflib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import tarfile
import uuid

import requests

sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_template as t
from exchange_release import require

cpu='lab-cpu-small'
gpu='lab-gpu-t4'
pins={cpu:'44999cbd51f942d8b12d4a22ee0c75d96725888c1ed74287ef93d6e14e466791',
      gpu:'b0027c9aae0cc565eb1c0a87332aef6d8e9ed9b944e1158a18036b4b152b37da'}
old=json.loads((t.root/'target/prepare-r42-window.t2AuS33L/checks/active-templates.json').read_text())
d=t.directory


def marker(name):
    return d/(name+'-students.json')


def source(name):
    data=(d/(name+'.tar')).read_bytes()
    require(hashlib.sha256(data).hexdigest()==pins[name],'baseline drift')
    return tarfile.open(fileobj=io.BytesIO(data))


def body(name):
    with source(cpu) as f:
        base=f.extractfile('main.tf').read().decode().splitlines(True)
    # Use the reviewed R50 bytes even after later changes to the working tree.
    delta=subprocess.check_output(['git','show','310ce76b:deploy/coder-pilot/workspace/main.tf'],cwd=t.root)
    require(hashlib.sha256(delta).hexdigest()=='b09eb72e29dda68248a764ec972a3f160ed4af7cd59ef7c76df3a6096f4b972e','delta drift')
    new=delta.decode().splitlines(True)
    owners=[]
    for folder in ('r50-acceptance','r50-r22a','r50-r22b'):
        path=d.parent/folder
        binding=json.loads((path/'binding.json').read_text())
        require(json.loads((path/'volume.json').read_text())['binding']==binding,'binding drift')
        owners.append(str(uuid.UUID(binding['coder_uuid'])))
    require(len(set(owners))==3,'duplicates')
    enabled='contains('+json.dumps(owners)+', data.coder_workspace_owner.current.id)'
    out=io.BytesIO()
    with source(name) as f, tarfile.open(fileobj=out,mode='w') as dst:
        for item in f:
            if item.name!='main.tf':
                dst.addfile(item,f.extractfile(item) if item.isfile() else None)
                continue
            tf=f.extractfile(item).read().decode()
            for tag,i,j,x,y in difflib.SequenceMatcher(None,base,new,autojunk=False).get_opcodes():
                if tag=='equal':
                    continue
                before=''.join(base[i-3:j+1])
                after=''.join(base[i-3:i]+new[x:y]+base[j:j+1])
                require(tf.count(before)==1,'context '+str(i))
                tf=tf.replace(before,after)
            tf=tf.replace('[var.lab_policy_helper]',f'[{enabled} ? "{t.helper}" : var.lab_policy_helper]')
            tf=tf.replace('var.enable_exchange && local.gate_enabled',f'var.enable_exchange && {enabled} && local.gate_enabled')
            require(tf.count(enabled)==2,'owner gate')
            item.size=len(tf.encode())
            dst.addfile(item,io.BytesIO(tf.encode()))
    return out.getvalue()


def promote(token,rollback,*,body=body,marker=marker,old=old):
    s=requests.Session()
    s.trust_env=False
    s.headers['Coder-Session-Token']=token
    def api(path,change=None):
        r=s.request('PATCH' if change else 'GET',t.base+'/api/v2/'+path,timeout=20,
                    allow_redirects=False,json={'id':change} if change else None)
        require(r.status_code==200,'Coder HTTP '+str(r.status_code))
        return r.json()
    changes=[]
    for name in pins:
        path='templates/'+old[name]['template_id']
        data=json.loads(marker(name).read_text())
        require(data['sha']==hashlib.sha256(body(name)).hexdigest() and data['original']==old[name]['new_version'],'candidate')
        a,b=data['original'],data['id']
        if rollback:
            a,b=b,a
        active=api(path)
        require(active['name']==name and active['active_version_id'] in (a,b),'active drift')
        v=api('templateversions/'+b)
        require(v['template_id']==old[name]['template_id'] and v['job']['status']=='succeeded','import')
        if active['active_version_id']==a:
            changes.append((path,a,b))
    try:
        for path,a,b in changes:
            require(api(path)['active_version_id']==a,'concurrent change')
            api(path+'/versions',b)
            require(api(path)['active_version_id']==b,'switch failed')
    except BaseException:
        for path,a,b in reversed(changes):
            if api(path)['active_version_id']==b:
                api(path+'/versions',a)
        raise
    print('PASS CPU and GPU active versions verified', 'rollback' if rollback else 'rollout')


if __name__=='__main__':
    os.umask(0o077)
    require(sys.argv[1:] in (['--stage'],['--trial'],['--activate'],['--rollback']),'mode')
    if sys.argv[1]=='--trial':
        import exchange_workspace as w
        with w.login(w.a) as s:
            w.preflight(s)
            w.version=json.loads(marker(cpu).read_text())
            require(w.version['sha']==hashlib.sha256(body(cpu)).hexdigest(),'CPU drift')
            w.trial(s,persistent=True)
    else:
        with t.trial_support.maintenance(d) as token:
            if sys.argv[1]=='--stage':
                for name in pins:
                    t.stage(token,body(name),old[name],marker(name),name,'r50-students-')
            else:
                promote(token,sys.argv[1]=='--rollback')
