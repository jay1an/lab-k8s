"""Bounded end-to-end R58 checks. Only use the stopped R44 QA identity and a new CPU workspace."""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import textwrap
import time
import uuid
import zlib

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import services as svc
from r57 import workspace as ws
from r52 import accept as g

require=svc.require
w=svc.tpl.w
owner=svc.owner
auth=svc.p.identity
P=auth.platform
jobs=P+'/training/jobs'
folder=svc.build.target
store=folder/'trial.json'
baseline=dict(cpu_millicores=1000,memory_bytes=2<<30,gpu_standard=0,gpu_premium=0,max_workspaces=1,
              scratch_bytes=0,home_bytes=10<<30)
finished={'succeeded','cancelled','failed','timed_out'}
api=auth.api


def quota(op,enable):
    path=P+'/admin/users/'+owner
    member=api(op,path)
    current=member['limits']
    if 'limits' not in g.state:
        require(enable and current==baseline,'unexpected pilot limits')
        g.save(limits=current)
    elevated=dict(baseline,cpu_millicores=2000,memory_bytes=4<<30,gpu_standard=1)
    require(current in (baseline,elevated) and g.state['limits']==baseline,'concurrent limits change')
    desired=elevated if enable else baseline
    if current!=desired:
        require(member.get("settings_revision"), "quota service needs a settings revision")
        changes = {key: val for key, val in desired.items() if current.get(key) != val}
        res=op.patch(auth.base+path+"/settings",json=dict(limits=changes,expected_revision=member['settings_revision'],reason=g.name+' CPU + GPU Job'),
            headers={'Idempotency-Key':str(uuid.uuid4())},timeout=15,allow_redirects=False)
        require(res.status_code==200 and res.json()['limits']==desired,'quota HTTP '+str(res.status_code))
    print('QA CPU, GiB, GPU ceilings',desired['cpu_millicores']//1000,desired['memory_bytes']>>30,desired['gpu_standard'])


def operator():
    admin,=[a for a,roles in auth.cloud['accounts']() if a['username']=='r8-admin' and 'admin' in roles]
    return w.login(admin)


def setup(s):
    state=g.state
    require(not state.get('revoked') and not state.get('deleted'),'retired pilot')
    if 'wid' not in state:
        require(ws.clean(s),'unrelated usage')
        with operator() as admin:
            g.grant(s,admin)
    setup_cpu(s)


def setup_cpu(s):
    """Create only the test CPU workspace. No quota or grant writes here."""
    state=g.state
    require(not state.get('deleted'),'retired pilot')
    if 'wid' not in state:
        require(ws.clean(s),'unrelated usage')
        require(api(s,'/api/v2/templates/'+g.template)['active_version_id']==g.version,'active template drift')
        opts={key:value for key,value in ws.params.items() if key!='personal_image_id'}
        require(opts['gpu_count']=='0' and opts['environment']=='cpu-dev-diagnostics-r26','unexpected environment')
        require(not any(row['name']==g.name for row in api(s,'/api/v2/workspaces?q=owner:me')['workspaces']),'name conflict')
        item=w.api(s,'/api/v2/users/'+owner+'/workspaces',dict(template_id=g.template,name=g.name,
            rich_parameter_values=[dict(name=a,value=b) for a,b in opts.items()]))
        b=ws.check_item(item,state)
        g.save(wid=item['id'],build=b['id'])
        print('Created temporary CPU workspace',g.name)
    b=ws.wait(s,state)
    require(b['transition']=='start','unexpected stopped CPU workspace')
    pod,=g.pods()
    require(all('nvidia.com/gpu' not in c['resources'].get('limits',{}) for c in pod['spec']['containers']),'GPU on CPU')
    print('PASS CPU workspace on',pod['spec']['nodeName'])


def terminal(s,code,*,timeout=90):
    marker='R58_PASS_'+secrets.token_hex(6)
    program="""from pathlib import Path
import json,os,hashlib
os.chdir(Path.home())
try:
"""+textwrap.indent(code,'    ')+"""
except Exception as exc:
    print('R53_ERROR_trial_'+type(exc).__name__,flush=True)
    raise
print("""+repr(marker)+""",flush=True)
"""
    encoded=base64.b64encode(zlib.compress(program.encode())).decode()
    g.terminal(s,"python -B -c \"import zlib,base64;exec(zlib.decompress(base64.b64decode('"+encoded+"')))\"",marker,timeout=timeout)


relative_sample = '训练 样本'


def entrypoint(nested):
    body=(here/'train.py').read_text()
    if nested:
        body=f"""
import os,sys
from pathlib import Path
data=Path({relative_sample!r})
assert data.samefile('/input') and os.statvfs(data).f_flag & os.ST_RDONLY
assert (data/'proof.txt').read_text()==sys.argv[2]
print('R69_RELATIVE_PASS',flush=True)
""" + body
    return body


def trial_input(nested):
    return g.name + ('/' + relative_sample if nested else '-input')


def install(s,*,nested=False):
    body=entrypoint(nested)
    require('proof' in g.state,'proof')
    terminal(s,f"""
for directory,files in [({g.name!r},{{'train.py':{body!r},'requirements.txt':'boltons==24.0.0\\n'}}),
                         ({trial_input(nested)!r},{{'proof.txt':{g.state['proof']!r}}})]:
    p=Path(directory)
    if not p.exists():
        p.mkdir(mode=0o700)
    assert not p.is_symlink() and p.is_dir()
    for filename,content in files.items():
        item=p/filename
        if not item.exists():
            with item.open('x') as f:
                f.write(content)
        assert not item.is_symlink() and item.read_text()==content
""")
    g.save(installed=True)
    print('PASS project and private input on QA home via Coder terminal')


def check(s,task):
    job=api(s,jobs+'/'+str(uuid.UUID(task)))
    require(job['id']==task and job['output']=='LabRuns/'+task and job['spec']['project']==g.name,'wrong task')
    return job


def submit(s,mode):
    require(g.state.get('installed') and mode in ('ok','hold','error','revoke','cancel','timeout','missing','queued'),'fixture')
    spec=dict(project=g.name,script='missing.py' if mode=='missing' else 'train.py',args=[mode,g.state['proof']],
              input=g.name+'-input',requirements=mode in ('ok','hold'),minutes=1 if mode=='timeout' else 5,cpu=1,memory_gib=2)
    if mode=='queued':
        spec['cpu']=2
    token=str(uuid.uuid4())
    if g.state.get('pending'):
        token=g.state['pending']
        require(g.state['pending_spec']==spec,'pending task mismatch')
    g.save(pending=token,pending_spec=spec)
    def send():
        res=s.post(auth.base+jobs,json=spec,headers={'Idempotency-Key':token},timeout=20,allow_redirects=False)
        if res.status_code not in (200,201):
            err=res.json() if 'json' in res.headers.get('Content-Type','') else {}
            print('HTTP',res.status_code,err.get('code'),(err.get('details') or {}).get('reason'))
            raise RuntimeError('submission failed')
        return res.json()['id']
    task=send()
    require(send()==task,'duplicate submission')
    g.save(tasks={**g.state['tasks'],task:mode},pending=None,pending_spec=None,last=task)
    print('PASS idempotent job submission',mode,task)
    return task


def wait(s,task,until=None,timeout=210):
    last=None
    started=time.monotonic()
    while time.monotonic()-started<timeout:
        job=check(s,task)
        phase=job['status'],job.get('reason'),job.get('exit_code')
        if phase!=last:
            print(round(time.monotonic()-started,1),'s',*phase,'log chars',len(job.get('log_tail','')))
            last=phase
        if job['status'] in finished or until and until(job):
            return job
        time.sleep(1.5)
    raise RuntimeError('trial timeout')


def status(s):
    if 'wid' in g.state and not g.state.get('deleted'):
        ws.describe(s,g.state)
    for task,mode in g.state['tasks'].items():
        job=check(s,task)
        print(mode,task,job['status'],job.get('reason'),job.get('exit_code'),'log chars',len(job.get('log_tail','')))
    u=api(s,P+'/me')['usage']
    print('usage',u['usage'],'reserved',u['reserved'])
    print('standard GPUs',api(s,P+'/gpu-types')['tiers']['standard'])


def validate(s,job,mode):
    expected={'ok':'succeeded','hold':'succeeded','error':'failed','revoke':'cancelled','cancel':'cancelled',
              'timeout':'timed_out','missing':'failed','queued':'cancelled'}[mode]
    require(job['status']==expected,'unexpected outcome')
    if mode in ('ok','hold'):
        require(job['exit_code']==0 and 'R58_FINISHED '+mode in job.get('log_tail',''),'missing success log')
        task=job['id']
        terminal(s,f"""
p=Path('LabRuns')/{task!r}
assert (p/'project'/'result.pt').stat().st_size>0
data=json.loads((p/'project'/'result.json').read_text())
assert data['proof']=={g.state['proof']!r} and data['mode']=={mode!r} and data['final']<data['initial']*.001
assert 'R58_FINISHED '+{mode!r} in (p/'console.log').read_text()
assert not (Path({g.name!r})/'result.pt').exists()
""")
        print('PASS task checkpoint, loss, proof and disk log; source unchanged')
    if mode=='missing':
        require(job.get('reason')=='script_missing','wrong preparation reason')
    if mode=='error':
        require(job.get('exit_code')==17 and 'R58_EXPECTED_ERROR' in job.get('log_tail',''),'missing error log')
    for _ in range(24):
        usage=api(s,P+'/me')['usage']
        gpu=api(s,P+'/gpu-types')['tiers']['standard']
        if (usage['usage']['gpu_standard']==0 and usage['reserved']['gpu_standard']==0 and
            usage['usage']['cpu_millicores']==1000 and usage['usage']['workspaces']==1 and
            usage['usage']['memory_bytes']==2<<30 and not usage['reserved']['cpu_millicores']):
            break
        time.sleep(1)
    else:
        raise RuntimeError('training resources not released')
    for resource in ('jobs','pods'):
        require(not g.get(resource,'-n',w.ns,'-l','app=lab-training')['items'],'task remains '+resource)
    g.save(verified={**g.state.get('verified',{}),job['id']:mode})
    print('PASS',mode,'only the CPU workspace remains. Available GPUs',gpu['available'])


def revoke(op):
    grant=g.state['grant']
    row=g.post(op,P+'/admin/grants/'+grant+'/revoke',dict(reason=g.name+' grant test',stop_running=False))
    require(row['id']==grant and row['revoked_at'],'revoke')
    g.save(revoked=True)


def cleanup_cpu(s,verified_mode,*,nested=False,exchange=False,expected_entrypoint=None):
    state=g.state
    require(verified_mode in ('ok','hold'),'expected successful training mode')
    require(state.get('wid') and state.get('tasks') and not state.get('pending'),'incomplete trial')
    for task in state['tasks']:
        checked = check(s,task)
        require(checked['status'] in finished,'unfinished task')
        require(checked['spec'].get('project_source') == ('exchange' if exchange else None), 'unexpected source')
    require(not any(j['status'] not in finished for j in api(s,jobs)['items']),'another QA task')
    if not state.get('clean'):
        require(state.get('installed') and verified_mode in state.get('verified',{}).values() and state.get('independent'),
                'unverified run')
        if ws.check_item(api(s,ws.path(state)),state)['status']=='stopped':
            ws.transition(s,state,'start')
        # Never remove a shared parent directory, pre-existing project or unknown file.
        terminal(s,f"""
import shutil
project=Path({g.name!r})
inputs=Path({trial_input(nested)!r})
proof={g.state['proof']!r}
script={hashlib.sha256((entrypoint(nested) if expected_entrypoint is None else expected_entrypoint).encode()).hexdigest()!r}
extra={repr({relative_sample}) if nested else 'set()'}
def check_dir(p):
    assert p.is_dir() and not p.is_symlink()
def check_project(p):
    check_dir(p)
    assert not (p/'train.py').is_symlink() and hashlib.sha256((p/'train.py').read_bytes()).hexdigest()==script
    assert not (p/'requirements.txt').is_symlink() and (p/'requirements.txt').read_text()=='boltons==24.0.0\\n'
check_dir(Path('LabRuns'))
todelete=[]
for item in {list(state['tasks'])!r}:
    p=Path('LabRuns')/item
    assert not p.is_symlink()
    if not p.exists():
        continue
    check_dir(p)
    assert set(f.name for f in p.iterdir())<={{'project','console.log','packages'}}
    copy=p/'project'
    check_project(copy)
    assert set(f.name for f in copy.iterdir())<={{'train.py','requirements.txt','result.pt','result.json'}}|extra
    for name in extra:
        check_dir(copy/name)
        assert not list((copy/name).iterdir())
    if (copy/'result.json').exists():
        assert not (copy/'result.json').is_symlink() and json.loads((copy/'result.json').read_text())['proof']==proof
    todelete.append(p)
if {exchange!r}:
    # This test never installs a Home project or Home input folder.
    # An unrelated directory of the same name must never be removed.
    assert not os.path.lexists(project) and not os.path.lexists(inputs)
elif project.exists():
    check_project(project)
    assert set(f.name for f in project.iterdir())=={{'train.py','requirements.txt'}}|extra
    if extra:
        check_dir(inputs)
    todelete.append(project)
if not {exchange!r} and inputs.exists():
    check_dir(inputs)
    assert set(f.name for f in inputs.iterdir())=={{'proof.txt'}} and not (inputs/'proof.txt').is_symlink() and (inputs/'proof.txt').read_text()==proof
    if not extra:
        todelete.append(inputs)
assert shutil.rmtree.avoids_symlink_attacks
for p in todelete:
    shutil.rmtree(p)
    assert not p.exists()
""")
        g.save(clean=True)
        print('PASS removed only QA fixtures and registered outputs')
    if not state.get('deleted'):
        b=ws.check_item(api(s,ws.path(state)),state)
        if b['status']=='running':
            ws.transition(s,state,'stop')
        ws.released(s,state)
        ws.transition(s,state,'delete')
        ws.released(s,state)
        g.save(deleted=True)


def cleanup(s):
    state=g.state
    cleanup_cpu(s,'hold')
    with operator() as op:
        g.close(s,op)
    require(w.read(s)['status']=='stopped','original workspace state')
    require(not any(x['id']==state['wid'] for x in api(s,'/api/v2/workspaces?q=owner:me')['workspaces']),'workspace remains')


def advanced(s,mode,*,before_cancel=None):
    state=g.state
    require(before_cancel is None or mode=='cancel','unexpected checkpoint')
    if mode=='close':
        return cleanup(s)
    if mode=='start':
        return ws.transition(s,state,'start')
    if mode=='inspect':
        return validate(s,check(s,state['last']),state['tasks'][state['last']])
    require(mode in ('queued','hold','cancel','revoke'),'mode')
    task=submit(s,mode)
    if mode=='queued':
        j=wait(s,task,lambda j:j['status']=='queued' and j.get('reason')=='waiting_for_quota')
        require(j['status']=='queued' and not api(s,P+'/me')['usage']['usage']['gpu_standard'],'queue used GPU')
        require(not g.get('pods','-n',w.ns,'-l','app=lab-training')['items'],'queue pod')
        g.post(s,jobs+'/'+task+'/cancel',{})
        print('PASS waiting for CPU quota without card or Pod')
    else:
        j=wait(s,task,lambda j:j['status']=='running' and 'R58_TRAINED '+mode in j.get('log_tail',''))
        require(j['status']=='running','not running')
        pod,=g.get('pods','-n',w.ns,'-l','app=lab-training')['items']
        spec=pod['spec']
        c,=spec['containers']
        require(c['resources']['limits']['nvidia.com/gpu']=='1' and not spec['automountServiceAccountToken'] and
            c['image'].startswith('lab.local/gpu-dev@sha256:') and spec['priorityClassName']=='lab-batch','GPU contract')
        mounts={v['mountPath']:v for v in c['volumeMounts']}
        require(mounts['/input']['readOnly'] and mounts['/run/lab']['subPath']==j['output'] and
                not set(mounts)&{'/datasets','/models','/exchange','/source'},'mount contract')
        current=api(s,P+'/me')['usage']['usage']
        require(current['gpu_standard']==1 and current['workspaces']==1 and current['cpu_millicores']==2000,'wrong usage')
        print('PASS one CPU workspace plus independent single GPU job on',spec['nodeName'])
        other,=[a for a,_ in auth.cloud['accounts']() if a['username']=='r22b']
        with w.login(other) as foreign:
            require(foreign.get(auth.base+jobs+'/'+task,timeout=10,allow_redirects=False).status_code==404,'job visibility')
        print('PASS separate student cannot see QA run or logs')
        if mode=='hold' or before_cancel:
            ws.transition(s,state,'stop')
            for _ in range(42):
                used=api(s,P+'/me')['usage']['usage']
                if used['workspaces']==0 and used['cpu_millicores']==1000 and used['gpu_standard']==1 and not g.pods():
                    break
                time.sleep(1)
            else:
                raise RuntimeError('CPU shutdown pending')
            require(check(s,task)['status']=='running','job stopped with CPU')
            current=api(s,P+'/gpu-types')['tiers']['standard']
            print('PASS independent job still running with CPU workspace stopped, cards',current)
            require(current.get('available')==3,'GPU count drift')
            if before_cancel:
                before_cancel(s,task,pod)
            else:
                g.save(independent=True)
        if mode=='cancel':
            for _ in range(2):
                g.post(s,jobs+'/'+task+'/cancel',{})
        elif mode=='revoke':
            with operator() as op:
                revoke(op)
    job=wait(s,task)
    if mode=='hold' or before_cancel:
        expected='cancelled' if before_cancel else 'succeeded'
        require(job['status']==expected and not g.pods(),'training did not outlive CPU')
        ws.released(s,state)
        ws.transition(s,state,'start')
    if mode=='revoke':
        require(job['reason']=='access_changed','grant did not stop training')
    validate(s,job,mode)


def exercise(s,mode):
    if mode=='setup':
        setup(s)
        install(s)
    elif mode=='status':
        status(s)
    elif mode=='wait':
        wait(s,g.state['last'])
    elif mode=='stop-task':
        task=g.state['last']
        job=check(s,task)
        if job['status'] not in finished:
            g.post(s,jobs+'/'+task+'/cancel',{})
        wait(s,task)
    elif mode in ('ok','missing','error','timeout'):
        job=wait(s,submit(s,mode))
        validate(s,job,mode)
    else:
        advanced(s,mode)


def init(mode,*,current_cpu=False,expected_cpu=None):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    g.file=ws.store=store
    g.quota=quota
    g.template=svc.tpl.template_id
    g.version=(expected_cpu or svc.versions[svc.tpl.r.cpu]) if current_cpu else svc.tpl.initial
    require(g.owner==owner==w.b['coder_uuid'] and svc.studentNS==w.ns,'QA scope')
    if not store.exists():
        require(mode=='setup','no active trial')
        g.state=dict(name='r58-'+secrets.token_hex(5),vid=g.version,proof=secrets.token_hex(12),tasks={})
        g.save()
    else:
        g.state=json.loads(store.read_text())
    g.name=g.state['name']
    require(re.fullmatch(r'r58-[0-9a-f]{10}',g.name) and g.version==g.state['vid'],'trial scope')


def main():
    os.umask(0o077)
    require(len(sys.argv)==2 and svc.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','scope')
    mode=sys.argv[1]
    with (folder/'trial.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('已有单账号验收正在运行')
        init(mode)
        with w.login(w.a) as s:
            require(w.read(s)['status']=='stopped','existing QA workspace changed')
            s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            exercise(s,mode)


if __name__=='__main__':
    main()
