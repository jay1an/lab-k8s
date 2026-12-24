"""Acceptance on the QA account only, on inactive versions. Keep all student workspaces unchanged."""
import fcntl
from dataclasses import dataclass
from collections.abc import Callable
import json
import os
from pathlib import Path
import secrets
import sys

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import templates as mod
import trial as t
from trial import g,w,require

choices={'cpu':'cpu-dev-diagnostics-r26','code':'cpu-vscode-web-v4-145-2','gpu':'gpu-t4-pytorch-r33'}


@dataclass(frozen=True)
class Candidate:
    """Explicit inputs allow later releases to reuse the same tested QA cleanup."""
    version: str
    previous: str
    cli_digest: str
    receipt: Path
    label: str
    exchange: bool = False
    extra_check: Callable | None = None


def receipt(env):
    return mod.folder/(env+'-'+mod.version(mod.r.gpu if env=='gpu' else mod.r.cpu)+'.json')


def compare(s,name,candidate=None):
    def params(version):
        rows=t.api(s,'/api/v2/templateversions/'+version+'/rich-parameters')
        return {v['name']:({k:v.get(k) for k in ['default_value','required','type','mutable','validation_regex',
              'validation_min','validation_max','validation_monotonic','ephemeral']},[o['value'] for o in v.get('options') or []])
              for v in rows}
    current, prior = (candidate.version, candidate.previous) if candidate else (mod.version(name), mod.src.version(name))
    require(params(current)==params(prior),'template input contract changed')
    print('PASS rich parameters, defaults, option values and validation',name)


def init(env,candidate=None):
    gpu=env=='gpu'
    n=mod.r.gpu if gpu else mod.r.cpu
    g.version=candidate.version if candidate else mod.version(n)
    g.template=mod.r.old[n]['template_id']
    g.file=candidate.receipt if candidate else receipt(env)
    g.state=json.loads(g.file.read_text()) if g.file.exists() else {}
    prefix = (candidate.label if candidate else 'r58') + '-' + env + '-'
    g.name=g.state.get('name',prefix+secrets.token_hex(4))
    require(g.name.startswith(prefix) and g.owner==t.owner and w.a['username']=='r44qaabf396','wrong account')
    require(not g.state or g.state.get('vid')==g.version,'receipt belongs to another version')
    return n


def new(s,env):
    require(t.ws.clean(s) and not g.state.get('wid'),'unexpected usage')
    g.save(name=g.name,vid=g.version,env=env)
    if env=='gpu':
        with t.operator() as op:
            g.grant(s,op)
    ws=t.api(s,'/api/v2/workspaces?q=owner:me')['workspaces']
    require(not any(x['name']==g.name for x in ws),'workspace name in use')
    opts=dict(cpu='1',memory='2',host='auto',environment=choices[env],gpu_count='0')
    if env=='gpu':
        opts.update(gpu_count='1',gpu_type_id='tesla-t4-16gb')
    wip=w.api(s,'/api/v2/users/'+t.owner+'/workspaces',dict(name=g.name,template_version_id=g.version,
              rich_parameter_values=[dict(name=k,value=v) for k,v in opts.items()]))
    require(wip['owner_id']==t.owner and wip['id']!=w.wid and wip['template_id']==g.template and
            wip['latest_build']['template_version_id']==g.version,'workspace mismatch')
    g.save(wid=wip['id'],build=wip['latest_build']['id'])
    print('Created QA workspace',g.name,'using selected template version',g.version)


def validate(s,env,candidate=None):
    b=t.ws.wait(s,g.state)
    require(g.ws(s)['id']==b['id'] and b['status']=='running','unexpected workspace')
    pod,=g.pods()
    dev,=[c for c in pod['spec']['containers'] if c['name']=='dev']
    require(dev['image']==mod.svc.pin.catalog.refs[choices[env]] and
            dev['resources']['limits'].get('nvidia.com/gpu','0')==str(int(env=='gpu')),'resource mismatch')
    t.terminal(s,f"""
import base64,shutil,tempfile,subprocess,sys
assert shutil.which('lab')=='/tmp/lab-student-env/bin/lab'
assert hashlib.sha256(Path('/tmp/lab-student-env/lab_train.py').read_bytes()).hexdigest()=={candidate.cli_digest if candidate else mod.tool_sha!r}
assert os.environ['VIRTUAL_ENV'] in sys.executable
assert '/simple/' in os.environ['PIP_INDEX_URL']
with tempfile.TemporaryDirectory(dir=Path.home(),prefix='r58-demo-') as folder:
    Path(folder,'train.py').write_text('raise RuntimeError()')
    ans=subprocess.check_output(['lab','train','python','train.py','--epochs','20'],cwd=folder,text=True).strip()
    assert ans.startswith('https://coder.lab.apple1ab.site/lab/training/new#train=')
    j=json.loads(base64.urlsafe_b64decode(ans.split('#train=')[1]+'==='))
    assert j['project']==Path(folder).name and j['script']=='train.py' and j['args']==['--epochs','20']
""")
    if candidate and candidate.exchange:
        t.terminal(s,"""
import base64, tempfile, subprocess
with tempfile.TemporaryDirectory(dir='/exchange', prefix='r71-cli-') as folder:
    data = Path(folder, '数据 样本')
    data.mkdir()
    Path(folder, 'train.py').write_text('raise RuntimeError("do not execute")')
    url = subprocess.check_output(['lab','train','--input',str(data),'train.py','--epochs','2'],cwd=folder,text=True).strip()
    spec = json.loads(base64.urlsafe_b64decode(url.split('#train=')[1]+'==='))
    assert spec['project_source']==spec['input_source']=='exchange'
    assert spec['project']==Path(folder).name and spec['input']==spec['project']+'/数据 样本'
    assert spec['script']=='train.py' and spec['args']==['--epochs','2']
""")
        print('PASS exchange CLI project, nested Unicode data and script')
    if env=='gpu':
        t.terminal(s,"import torch;assert torch.cuda.is_available() and torch.cuda.device_count()==1 and (torch.arange(8,device='cuda').sum().item()==28)")
    if candidate and candidate.extra_check:
        candidate.extra_check(s, env)
    times=t.api(s,'/api/v2/workspacebuilds/'+b['id']+'/timings')
    def stamp(a):
        return g.datetime.datetime.fromisoformat(a.replace('Z','+00:00')).timestamp()
    duration=round(max(stamp(x['ended_at']) for rows in times.values() for x in (rows or []) if x.get('ended_at'))-stamp(b['created_at']),2)
    g.save(verified=True,seconds=duration)
    print('PASS CLI, environment and resource limits',env,duration,'s on',pod['spec']['nodeName'])


def transition(s,action):
    current=g.ws(s)
    require(current['status'] in {'stop':('running','failed'),'delete':('stopped',)}[action] and
            current['id']==g.state['build'] and current['template_version_id']==g.version,'unexpected build')
    b=w.api(s,t.ws.path(g.state)+'/builds',dict(transition=action))
    require(b['workspace_id']==g.state['wid'] and b['template_version_id']==g.version,'transition drift')
    g.save(build=b['id'])
    return t.ws.wait(s,g.state)


def retire(s):
    if 'wid' in g.state and not g.state.get('deleted'):
        b=g.ws(s)
        require(b['id']==g.state['build'] and b['template_version_id']==g.version and g.state['wid']!=w.wid,'workspace drift')
        if b['transition']=='start' and b['status'] in ('running','failed'):
            b=transition(s,'stop')
        if b['transition']=='stop':
            if b['status']!='stopped':
                t.ws.wait(s,g.state)
            g.release(s)
            b=transition(s,'delete')
        require(b['transition']=='delete','build in progress')
        if b['job']['status']!='succeeded':
            t.ws.wait(s,g.state)
        g.release(s)
        g.save(deleted=True)
    if 'grant' in g.state and not g.state.get('restored'):
        if 'wid' not in g.state:
            require(t.ws.clean(s) and not any(x['name']==g.name for x in t.api(s,'/api/v2/workspaces?q=owner:me')['workspaces']),'incomplete creation')
            with t.operator() as op:
                if not g.state.get('revoked'):
                    t.revoke(op)
                g.quota(op,False)
            g.save(restored=True)
        else:
            with t.operator() as op:
                g.close(s,op)
    require(w.read(s)['status']=='stopped' and t.ws.clean(s),'unexpected QA activity')


def run(s,env,cleanup=False,*,candidate=None):
    name=init(env,candidate)
    if g.state.get('deleted') and (env!='gpu' or g.state.get('restored')):
        require(cleanup or g.state.get('verified'),'prior trial failed, review before repeating')
        print('Closed',env)
        return
    if cleanup:
        return retire(s)
    require(w.read(s)['status']=='stopped','QA busy')
    compare(s,name,candidate)
    try:
        if 'wid' not in g.state:
            new(s,env)
        validate(s,env,candidate)
    finally:
        retire(s)


if __name__=='__main__':
    os.umask(0o077)
    require(len(sys.argv) in (2,3) and sys.argv[1] in choices and sys.argv[2:] in ([],['--cleanup']),'environment')
    require(mod.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    with (t.folder/'trial.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_NB|fcntl.LOCK_EX)
        with w.login(w.a) as s:
            s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            run(s,sys.argv[1],len(sys.argv)>2)
