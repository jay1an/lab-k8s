"""Browser checks for the R58 pilot. With --submit use only the enrolled synthetic project."""
import argparse
import base64
import hashlib
import secrets
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r58'))
import trial as t


def terminal_link(s,state):
    t.require(state.get('installed') and not state.get('deleted') and not state.get('clean'),'no CPU fixture')
    project=state['name']
    spec=dict(project=project,script='train.py',args=['--epochs','20','--name','实验 A'],
              requirements=True,minutes=30,cpu=1,memory_gib=2,input=project+'-input')
    json_bytes=json.dumps(spec,ensure_ascii=False,separators=(',',':')).encode()
    url='https://coder.lab.apple1ab.site/lab/training/new#train='+base64.urlsafe_b64encode(json_bytes).decode().rstrip('=')
    helper=(root/'deploy/workspace-images/student-env/lab_train.py').read_text()
    work='/tmp/lab-training-'+secrets.token_hex(10)
    dest=work+'/lab'
    t.terminal(s,f"Path({work!r}).mkdir(mode=0o700)")
    try:
        for start in range(0,len(helper),1600):
            t.terminal(s,f"""
p=Path({dest!r})
assert not p.is_symlink() and (not p.exists() or p.is_file())
with p.open('a') as f:
    f.write({helper[start:start+1600]!r})
""")
        t.terminal(s,f"""
import subprocess,sys
assert hashlib.sha256(Path({dest!r}).read_bytes()).hexdigest()=={hashlib.sha256(helper.encode()).hexdigest()!r}
p=subprocess.run([sys.executable,'-IB',{dest!r},'train','--minutes','30','--input',{spec['input']!r},
                  'python','train.py','--epochs','20','--name','实验 A'],cwd={project!r},capture_output=True,text=True,check=True)
assert p.stdout.strip()=={url!r}
""")
    finally:
        t.terminal(s,f"Path({dest!r}).unlink(missing_ok=True);Path({work!r}).rmdir()")
    print('PASS terminal link on actual project')
    return url


def run(s,preview=None,mode=None,cli=False,*,check_queue=False):
    state=t.g.state
    name=state['name']
    items=t.api(s,t.jobs)['items']
    old={j['id'] for j in items}
    previous=None
    if not mode:
        known=next((j for j in items if j['id'] in state['tasks'] and j['status']=='succeeded'
                    and j['spec']['project']==name and j['spec']['script']=='train.py'
                    and j['spec']['input']==name+'-input'),None)
        t.require(known is not None,'no successful journalled task for the browser check')
        previous=dict(id=known['id'],spec=known['spec'])
    if mode:
        t.require(state.get('installed') and not state.get('revoked') and not state.get('deleted'),'no active pilot')
        t.require(all(j['status'] in t.finished for j in items),'pending task')
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                  httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in s.cookies
             if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    args=dict(cookies=cookies,preview=preview,name=name,proof=state['proof'],mode=mode,previous=previous,link=terminal_link(s,state) if cli else None)
    if check_queue:
        t.require(mode=='ok' and not cli and t.store==root/'target/r60/batch.json' and
                  t.w.a['username']=='r44qaabf396' and not state['tasks'] and
                  t.owner==t.api(s,'/api/v2/users/me')['id']==t.api(s,t.P+'/me')['subject']['coder_user_id'],
                  'not the synthetic queue trial')
        build=t.ws.check_item(t.api(s,t.ws.path(state)),state)
        t.require(build['status']=='running' and build['transition']=='start','CPU not running')
        args['queue']=dict(owner=t.owner,wid=state['wid'],version=state['vid'])
    try:
        subprocess.run(['node',Path(__file__).with_suffix('.cjs')],input=json.dumps(args),text=True,cwd=root,check=True,
                       timeout=210 if check_queue else 145)
    finally:
        if mode:
            new=[j for j in t.api(s,t.jobs)['items'] if j['id'] not in old and j['spec']['project']==name and
                j['spec']['script']=='train.py' and j['spec']['args']==[mode,state['proof']]]
            for j in new:
                t.g.save(tasks={**state['tasks'],j['id']:mode},last=j['id'])
            if check_queue and len(new)==1:
                after=t.api(s,t.ws.path(state))
                b=after['latest_build']
                if b['id']!=state['build']:
                    t.ws.check_item(after,dict(state,build=b['id']))
                    t.require(b['transition']=='stop' and b['build_number']==build['build_number']+1 and
                              b['workspace_id']==state['wid'] and b['workspace_owner_id']==t.owner and
                              new[0]['spec']['cpu']==2,'unexpected workspace build')
                    t.g.save(build=b['id'],queue_release=new[0]['id'])
    if mode:
        j,=new
        if check_queue:
            t.require(state.get('queue_release')==j['id'] and j['status']=='succeeded' and
                      t.ws.check_item(t.api(s,t.ws.path(state)),state)['status']=='stopped',
                      'queue did not complete with CPU workspace stopped')
            t.ws.released(s,state)
            t.ws.transition(s,state,'start')
            print('PASS same GPU job finished after the CPU quota was returned')
        t.validate(s,t.check(s,j['id']),mode)


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',type=lambda x:str(Path(x).resolve(strict=True)))
    parser.add_argument('--submit',choices=['ok','cancel'])
    parser.add_argument('--cli',action='store_true')
    opts=parser.parse_args()
    t.require(not (opts.cli and opts.submit),'no automatic submission from terminal link')
    with (t.folder/'trial.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        t.init('status')
        with t.w.login(t.w.a) as session:
            run(session,opts.preview,opts.submit,opts.cli)
