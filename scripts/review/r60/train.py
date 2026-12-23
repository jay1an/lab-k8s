"""Bounded, journalled R44 batch regression against the active CPU template."""
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r58'))
import trial as t


def wait_for_handoff(session,task,pod):
    parent=pod['metadata']
    t.require(parent['name'].startswith('lab-train-'+task+'-'),'wrong Job Pod')
    end=time.monotonic()+80
    while time.monotonic()<end:
        helpers=t.g.get('pods','-n',t.w.ns,'--field-selector','metadata.name=lab-home-grace')['items']
        if helpers:
            helper,=helpers
            owner,=helper['metadata']['ownerReferences']
            if (not helper['metadata'].get('deletionTimestamp') and helper['status']['phase']=='Running' and
                    owner['kind']=='Pod' and owner['name']==parent['name'] and owner['uid']==parent['uid']):
                c,=helper['spec']['containers']
                t.require(not c.get('volumeMounts') and not c.get('volumeDevices') and
                          not helper['spec']['automountServiceAccountToken'] and
                          helper['spec']['nodeName']==pod['spec']['nodeName'] and
                          t.check(session,task)['status']=='running' and not t.g.pods(),'unexpected handoff')
                t.g.save(handoff=task)
                print('PASS live training owns the unmounted helper. Cancelling while CPU is off')
                return
        time.sleep(1)
    raise RuntimeError('training did not take over storage')


def pause_viewer(session):
    state=t.g.state
    t.require(state.get('verified',{}).get(state['last'])=='hold' and state.get('independent') and
              not state.get('clean') and not state.get('deleted') and state['wid']!=t.w.wid,'verified QA run only')
    t.require(t.check(session,state['last'])['status']=='succeeded' and
              all(j['status'] in t.finished for j in t.api(session,t.jobs)['items']),'QA task running')
    current=t.ws.check_item(t.api(session,t.ws.path(state)),state)
    if current['status']=='running':
        t.ws.transition(session,state,'stop')
    stopped=t.ws.check_item(t.api(session,t.ws.path(state)),state)
    t.require(stopped['status']=='stopped' and stopped['transition']=='stop','QA workspace not stopped')
    t.ws.released(session,state)
    return stopped


def open_output(session,preview,resume=False):
    state=t.g.state
    task=state['last']
    t.require(state.get('verified',{}).get(task)=='hold' and state.get('independent') and
              not state.get('clean') and not state.get('deleted'),'no verified output')
    if resume:
        before=pause_viewer(session)
        t.require(t.api(session,'/api/v2/users/me')['id']==t.owner==t.api(session,t.P+'/me')['subject']['coder_user_id']
                  and t.api(session,'/api/v2/templates/'+t.g.template)['active_version_id']==state['vid'],'QA identity or version')
        (root/'target/r65').mkdir(mode=0o700,exist_ok=True)
    else:
        t.require(t.check(session,task)['status']=='succeeded' and len(t.g.pods())==1,'test workspace')
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                  httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in session.cookies
             if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    data=dict(preview=preview,task=task,owner=t.owner,name=t.g.name,cookies=cookies)
    if resume:
        data['resume']=dict(wid=state['wid'],version=state['vid'])
    try:
        subprocess.run(['node',root/'scripts/review/r64/output.cjs'],input=json.dumps(data),text=True,
                       check=True,cwd=root,timeout=250 if resume else 160)
    finally:
        # If the browser exits after the single write, resume using its actual
        # build. Never guess a different workspace or send a second start.
        if resume:
            after=t.api(session,t.ws.path(state))
            b=after['latest_build']
            if b['id']!=before['id']:
                t.ws.check_item(after,dict(state,build=b['id']))
                t.require(b['transition']=='start' and b['build_number']==before['build_number']+1 and
                          b['workspace_id']==state['wid'] and b['workspace_owner_id']==t.owner and
                          b['initiator_id']==t.owner,'unexpected build after output check')
                t.g.save(build=b['id'])
    if resume:
        t.require(state['build']!=before['id'] and t.ws.wait(session,state)['status']=='running','CPU not ready')
        pod,=t.g.pods()
        t.require(all('nvidia.com/gpu' not in c['resources'].get('limits',{}) for c in pod['spec']['containers']),
                  'viewer consumed GPU')
        t.validate(session,t.check(session,task),'hold')
        print('PASS fresh browser start on CPU only. Original training output intact.')


def main(mode,preview=None):
    t.require(mode in ('setup','status','hold','start','inspect','close','stop-task','run','handoff','cancel-run',
                       'browser-run','open-output','browser-submit','finish-hold','queue-run','queue-submit',
                       'view-stage','view-output','pause-viewer'),'test action')
    full=mode in ('run','cancel-run','browser-run','queue-run','view-stage')
    if mode=='view-stage':
        t.require(preview,'preview required')
    t.require(t.svc.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','wrong cluster')
    os.umask(0o077)
    t.store=root/'target/r60/batch.json'
    t.store.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    (root/'target/r59/browser').mkdir(mode=0o700,parents=True,exist_ok=True)
    with (t.folder/'trial.lock').open('a') as lock, (root/'target/r59/browser/lock').open('a') as browser:
        for file in (lock,browser):
            try:
                fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit('已有工作区验收正在运行')
        if full and t.store.exists():
            # Preserve each closed trial. Never start over a partial teardown.
            old=json.loads(t.store.read_text())
            t.require(re.fullmatch(r'r58-[0-9a-f]{10}',old.get('name','')) and
                      all(old.get(k) is True for k in ('clean','deleted','revoked','restored','independent','installed')) and
                      old.get('pending') is None and old.get('pending_spec') is None and
                      'hold' in old.get('verified',{}).values() and
                      (old['verified'].get(old.get('last'))=='hold' or
                       old['verified'].get(old.get('last'))=='cancel' and old.get('handoff')==old['last']),
                      'resume the existing journal')
            archive=t.store.with_name('batch-'+old['name']+'-closed.json')
            t.require(not os.path.lexists(archive),'duplicate journal')
            t.store.rename(archive)
        fresh=(mode=='setup' or full) and not t.store.exists()
        t.require(not full or fresh,'resume the existing journal')
        t.init('setup' if fresh else mode,current_cpu=True)
        with t.w.login(t.w.a) as s:
            t.require(t.w.read(s)['status']=='stopped' and t.w.a['username']=='r44qaabf396','original workspace')
            s.headers['X-CSRF-Token']=t.w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            if fresh:
                t.require(t.ws.clean(s) and t.api(s,t.P+'/me')['usage']['limits']==t.baseline,'QA busy')
                t.require(t.api(s,t.P+'/gpu-types')['tiers']['standard']['available']>=2,'T4 busy')
                t.require(t.api(s,'/api/v2/templates/'+t.g.template)['active_version_id']==t.g.version,'CPU drift')
            steps=['setup','hold','handoff','close'] if mode=='cancel-run' else ['setup','hold','close']
            if mode=='view-stage':
                steps=['setup','hold','view-output','pause-viewer']
            if mode in ('browser-run','queue-run'):
                submit='queue-submit' if mode=='queue-run' else 'browser-submit'
                steps=['setup',submit,'hold','open-output','close']
            for step in (steps if full else [mode]):
                if step=='finish-hold':
                    state=t.g.state
                    task=state['last']
                    t.require(state.get('independent') and state['tasks'].get(task)=='hold' and
                              task not in state.get('verified',{}) and not state.get('clean') and
                              not state.get('deleted') and state.get('pending') is None,
                              'expected interrupted independent task')
                    job=t.wait(s,task)
                    t.require(job['status']=='succeeded','expected successful independent task')
                    b=t.ws.check_item(t.api(s,t.ws.path(state)),state)
                    if b['status']=='stopped':
                        t.ws.released(s,state)
                        t.ws.transition(s,state,'start')
                    else:
                        t.require(b['status']=='running','unexpected workspace state')
                    t.validate(s,job,'hold')
                elif step in ('browser-submit','queue-submit'):
                    t.require(not t.g.state['tasks'] and t.g.state.get('installed'),'fresh browser test only')
                    runpy.run_path(str(root/'scripts/review/r58/portal.py'))['run'](
                        s,preview,'ok',False,check_queue=step=='queue-submit')
                elif step in ('open-output','view-output'):
                    open_output(s,preview,resume=step=='view-output')
                elif step=='pause-viewer':
                    pause_viewer(s)
                elif step=='handoff':
                    t.require(t.g.state.get('independent') and 'hold' in t.g.state.get('verified',{}).values()
                              and 'cancel' not in t.g.state['tasks'].values(),'unexpected cancellation test')
                    t.advanced(s,'cancel',before_cancel=wait_for_handoff)
                else:
                    t.exercise(s,step)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('mode')
    parser.add_argument('--preview',type=lambda v:str(Path(v).resolve(strict=True)))
    args=parser.parse_args()
    main(args.mode,args.preview)
