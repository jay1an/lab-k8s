"""Real browser exercise. All transitions limited to a single new, journalled R44 workspace."""
import argparse
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from portal import root,t

sys.path.insert(0,str(root/'scripts/operations/r58'))
import template_test as prior
from trial import g,w,require

folder=root/'target/r59/browser'
params={k:v for k,v in t.ws.params.items() if k!='personal_image_id'}
cpu=t.svc.tpl.r.cpu
version=t.svc.versions[cpu]
private=t.svc.pin.version
gpu=t.svc.tpl.r.gpu
t4=t.svc.versions[gpu]
account='5453e237-fd55-41db-9610-4eb255ae3283'


def initialize(s,options):
    require(w.a['username']=='r44qaabf396' and g.owner==t.owner==account,'wrong QA account')
    require(t.api(s,'/api/v2/users/me')['id']==account,'wrong Coder user')
    require(t.api(s,t.P+'/me')['subject']['coder_user_id']==account,'wrong Policy user')
    g.file=folder/'current.json'
    g.template=t.svc.tpl.template_id
    if g.file.exists():
        g.state=json.loads(g.file.read_text())
        if g.state.get('deleted') and ('limits' not in g.state or g.state.get('restored')):
            g.file.replace(folder/(g.state['name']+'-closed.json'))
    if not g.file.exists():
        require(options.action in ('run','create') and t.ws.clean(s),'no active trial or QA busy')
        require(t.api(s,'/api/v2/templates/'+g.template)['active_version_id']==version,'current CPU template changed')
        g.state={}
        name='r59-'+secrets.token_hex(5)
        require(not any(w['name']==name for w in t.api(s,'/api/v2/workspaces?q=owner:me')['workspaces']),'name in use')
        g.save(name=name,vid=t4 if options.gpu else private if options.personal else version,steps=[],proof=secrets.token_hex(8),
               auto_stop=options.auto_stop)
    g.name=g.state['name']
    g.version=g.state['vid']
    require(re.fullmatch(r'r59-[a-f0-9]{10}',g.name) and g.version in (version,private,t4),'unexpected state')
    if options.action=='run':
        require((g.version==t4)==options.gpu and (g.version==private)==options.personal and
                g.state.get('auto_stop',0)==options.auto_stop,'trial plan changed')
    if g.version==t4:
        require(not options.personal and options.action in ('run','status','retire'),'GPU scope')
        g.template=t.svc.tpl.r.old[gpu]['template_id']
        require(t.api(s,'/api/v2/templates/'+g.template)['active_version_id']==t4,'T4 template changed')
        params.update(environment='gpu-t4-pytorch-r33',gpu_count='1',gpu_type_id='tesla-t4-16gb')
    if g.version==private:
        params.update(personal_image_id=t.ws.params['personal_image_id'])


def discover(s,required=True):
    rows=[r for r in t.api(s,'/api/v2/workspaces?q=owner:me')['workspaces'] if r['name']==g.name]
    if not rows and not required:
        return
    item,=rows
    b=item['latest_build']
    require(item['owner_id']==account and item['template_id']==g.template and item['id']!=w.wid
            and item['id']==g.state.get('wid',item['id']) and b['workspace_id']==item['id']
            and b['template_version_id']==g.version and b['workspace_owner_id']==account and b['initiator_id']==account,
            'unexpected workspace or build')
    values={e['name']:e['value'] for e in t.api(s,'/api/v2/workspacebuilds/'+b['id']+'/parameters')}
    require(params==values,'saved parameters mismatch')
    g.save(wid=item['id'],build=b['id'])
    print(g.name,b['transition'],b['status'],b['job']['status'])
    return b


def browser(s,action,options):
    if action=='create':
        require(not g.state.get('wid') and t.ws.clean(s) and not discover(s,False),'already exists')
    else:
        current=discover(s)
        expected='running' if action=='stop' else 'stopped'
        require(current['status']==expected and current['job']['status']=='succeeded','unexpected transition')
        if action=='start':
            require(t.ws.clean(s),'usage before start')
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in s.cookies
                if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    payload=dict(preview=options.preview,folder=str(folder),cookies=cookies,action=action,name=g.name,owner=account,watch=options.watch,
                 home=options.home and action!='create',autoStop=g.state.get('auto_stop',0),
                 version=g.version,wid=g.state.get('wid'),parameters=params,image=params.get('personal_image_id'))
    begin=time.monotonic()
    try:
        subprocess.run(['node',Path(__file__).with_suffix('.cjs')],input=json.dumps(payload),text=True,cwd=root,
                       timeout=280,check=True)
    finally:
        discover(s,False)
    g.save(steps=[*g.state['steps'],dict(action=action,elapsed=round(time.monotonic()-begin,2))])
    b=t.ws.wait(s,g.state)
    if action=='stop':
        require(b['status']=='stopped','running after stop')
        g.release(s)
        return
    require(b['status']=='running','not running')
    if g.state.get('auto_stop'):
        hours=g.state['auto_stop']
        detail=t.api(s,'/api/v2/workspaces/'+g.state['wid'])
        latest=detail['latest_build']
        require(detail['owner_id']==account and detail['ttl_ms']==hours*3600000 and latest['id']==b['id'],
                'schedule or latest build mismatch')
        elapsed=(datetime.fromisoformat(latest['deadline'])-datetime.fromisoformat(latest['created_at'])).total_seconds()
        require(hours*3600-5 <= elapsed <= hours*3600+180,'unexpected deadline')
        print('PASS Coder saved',hours,'h auto-stop and scheduled the current build')
    pod,=g.pods()
    dev,=[c for c in pod['spec']['containers'] if c['name']=='dev']
    require(dev['resources']['limits'].get('nvidia.com/gpu','0')==params['gpu_count'],'unexpected GPU')
    if g.version in (version,t4):
        require(dev['image']==t.svc.pin.catalog.refs[params['environment']],'image drift')
    if g.version==t4:
        t.terminal(s, '''
import torch
assert torch.cuda.is_available() and torch.cuda.device_count()==1 and 'T4' in torch.cuda.get_device_name(0)
x=torch.arange(100,device='cuda',dtype=torch.float32)
assert x.sum().item()==4950
''')
        print('PASS GPU PyTorch CUDA on one T4')
        return
    marker='.'+g.name+'-check'
    t.terminal(s, f"""
import shutil
assert shutil.which('lab' if {g.version==version} else 'python')
p=Path.home()/{marker!r}
if {action=='create'}:
    with p.open('x') as f:
        f.write({g.state['proof']!r})
else:
    assert p.is_file() and not p.is_symlink() and p.read_text()=={g.state['proof']!r}
    p.unlink()
""")
    g.save(marker=action=='create')
    print('PASS browser and terminal, persistent home',action,pod['spec']['nodeName'])


def test_schedule(s,options):
    """Only the newly created R44 workspace can receive the short canary TTL."""
    state=g.state
    b=discover(s)
    require(g.version==t4 and state['auto_stop']==2 and b['status']=='stopped' and b['transition']=='stop'
            and b['job']['status']=='succeeded' and state['wid']!=w.wid and t.ws.clean(s),'stopped QA GPU scope')
    path=t.ws.path(state)
    (root/'target/r65').mkdir(mode=0o700,exist_ok=True)
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                  httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in s.cookies
             if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    args=dict(preview=options.preview,cookies=cookies,name=g.name,owner=account,wid=state['wid'],build=b['id'])
    subprocess.run(['node',root/'scripts/review/r65/schedule.cjs'],input=json.dumps(args),text=True,cwd=root,
                   timeout=135,check=True)
    item=t.api(s,path)
    require(item['owner_id']==account and item['id']==state['wid'] and item['ttl_ms']==3600000 and
            item['latest_build']['id']==b['id'] and discover(s)['status']=='stopped' and t.ws.clean(s),'schedule drift')
    # No active browser, SSH or terminal during the one-minute canary. These
    # would count as interactive activity and extend the deadline.
    response=s.put(t.auth.base+path+'/ttl',json=dict(ttl_ms=60000),timeout=15,allow_redirects=False)
    require(response.status_code==204 and t.api(s,path)['ttl_ms']==60000 and
            discover(s)['id']==b['id'],'short QA-only schedule not applied')
    start=w.api(s,path+'/builds',dict(transition='start',template_version_id=t4))
    require(start['workspace_id']==state['wid'] and start['workspace_owner_id']==account and
            start['template_version_id']==t4 and start['transition']=='start' and
            start['build_number']==b['build_number']+1,'unexpected GPU build')
    g.save(build=start['id'],canary=start['id'])
    ready=t.ws.wait(s,state)
    require(ready['status']=='running' and ready['deadline'],'GPU not running')
    deadline=datetime.fromisoformat(ready['deadline'])
    pod,=g.pods()
    dev,=[c for c in pod['spec']['containers'] if c['name']=='dev']
    require(dev['resources']['limits'].get('nvidia.com/gpu')=='1' and
            dev['image']==t.svc.pin.catalog.refs[params['environment']],'wrong GPU or image')
    stamp=time.monotonic()
    print('PASS one T4 started, waiting for Coder auto-stop, without a connected client')
    while time.monotonic()-stamp<165:
        latest=t.api(s,path)['latest_build']
        if latest['id']!=start['id']:
            require(latest['workspace_id']==state['wid'] and latest['workspace_owner_id']==account and
                    latest['transition']=='stop' and latest['template_version_id']==t4 and
                    latest['build_number']==start['build_number']+1 and latest['reason']=='autostop',
                    'unexpected build at deadline')
            g.save(build=latest['id'],auto_stopped=latest['id'])
            require(t.ws.wait(s,state)['status']=='stopped','auto-stop incomplete')
            g.release(s)
            delay=(datetime.fromisoformat(latest['created_at'])-deadline).total_seconds()
            print('PASS automatic stop, seconds from expected deadline',round(delay,1))
            return
        time.sleep(3)
    raise RuntimeError('short automatic stop not observed; retire manually')


def retire(s):
    if not g.state.get('wid') and not discover(s,False):
        require(t.ws.clean(s),'unexpected usage')
        g.save(deleted=True)
    else:
        b=discover(s)
        if b['status']=='running' and g.state.get('marker'):
            t.terminal(s,f"""
p=Path.home()/{'.'+g.name+'-check'!r}
assert p.is_file() and not p.is_symlink() and p.read_text()=={g.state['proof']!r}
p.unlink()
""")
            g.save(marker=False)
        require(not g.state.get('marker'),'pending home round trip')
        prior.retire(s)
        require(t.ws.clean(s) and not discover(s,False),'retirement not verified')
    if g.version==t4 and 'limits' in g.state and not g.state.get('restored'):
        with t.operator() as admin:
            g.quota(admin,False)
        require(t.api(s,t.P+'/me')['usage']['limits']==g.state['limits'],'QA baseline drift')
        g.save(restored=True)
    print('PASS QA test removed. No changes to existing workspaces.')


def main(options):
    os.umask(0o077)
    folder.mkdir(exist_ok=True,parents=True,mode=0o700)
    with (folder/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_NB|fcntl.LOCK_EX)
        with w.login(w.a) as s:
            initialize(s,options)
            s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            if options.action=='status':
                discover(s,False)
                print('steps',g.state['steps'])
                return
            if g.version==t4 and options.action=='run':
                require(not g.state.get('wid') and not g.state.get('limits') and t.ws.clean(s),'QA busy')
                require(t.api(s,t.P+'/me')['usage']['limits']==t.baseline and
                        t.api(s,t.P+'/gpu-types')['tiers']['standard']['available']>=2,'capacity or QA drift')
                try:
                    with t.operator() as admin:
                        g.quota(admin,True)
                    browser(s,'create',options)
                    browser(s,'stop',options)
                    if options.schedule_check:
                        test_schedule(s,options)
                    if options.restart_gpu:
                        browser(s,'start',options)
                        browser(s,'stop',options)
                finally:
                    retire(s)
                return
            actions=['create','stop','start','stop','retire'] if options.action=='run' else [options.action]
            for action in actions:
                if action=='retire':
                    retire(s)
                else:
                    browser(s,action,options)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['run','status','create','start','stop','retire'])
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--personal',action='store_true')
    mode.add_argument('--gpu',action='store_true')
    p.add_argument('--restart-gpu',action='store_true',help='exercise one more T4 start and stop within the existing temporary QA budget')
    p.add_argument('--home',action='store_true',help='restart and stop from the overview')
    p.add_argument('--auto-stop',type=int,choices=[1,2,4,8],default=0)
    p.add_argument('--schedule-check',action='store_true',help='save a stopped schedule in the portal, then wait for a short QA-only Coder TTL')
    p.add_argument('--preview',type=lambda x:str(Path(x).resolve(strict=True)))
    p.add_argument('--watch',action='store_true',help='require a same-origin Coder notification on each transition')
    opts=p.parse_args()
    if opts.restart_gpu and not (opts.action=='run' and opts.gpu):
        p.error('--restart-gpu requires run --gpu')
    if opts.auto_stop and not (opts.action=='run' and opts.gpu):
        p.error('--auto-stop requires run --gpu')
    if opts.schedule_check and not (opts.action=='run' and opts.gpu and not opts.restart_gpu and opts.auto_stop==2):
        p.error('--schedule-check requires run --gpu --auto-stop 2, without --restart-gpu')
    main(opts)
