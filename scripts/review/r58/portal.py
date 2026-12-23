"""Browser checks for the R58 pilot. With --submit use only the enrolled synthetic project."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r58'))
import trial as t


def run(s,preview=None,mode=None):
    state=t.g.state
    name=state['name']
    items=t.api(s,t.jobs)['items']
    old={j['id'] for j in items}
    if mode:
        t.require(state.get('installed') and not state.get('revoked') and not state.get('deleted'),'no active pilot')
        t.require(all(j['status'] in t.finished for j in items),'pending task')
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                  httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in s.cookies
             if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    args=dict(cookies=cookies,preview=preview,name=name,proof=state['proof'],mode=mode)
    try:
        subprocess.run(['node',Path(__file__).with_suffix('.cjs')],input=json.dumps(args),text=True,cwd=root,check=True,timeout=145)
    finally:
        if mode:
            new=[j for j in t.api(s,t.jobs)['items'] if j['id'] not in old and j['spec']['project']==name and
                j['spec']['script']=='train.py' and j['spec']['args']==[mode,state['proof']]]
            for j in new:
                t.g.save(tasks={**state['tasks'],j['id']:mode},last=j['id'])
    if mode:
        j,=new
        t.validate(s,t.check(s,j['id']),mode)


if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--preview',type=lambda x:str(Path(x).resolve(strict=True)))
    parser.add_argument('--submit',choices=['ok','cancel'])
    opts=parser.parse_args()
    with (t.folder/'trial.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        t.init('status')
        with t.w.login(t.w.a) as session:
            run(session,opts.preview,opts.submit)
