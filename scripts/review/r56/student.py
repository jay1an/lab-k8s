"""Dedicated R44 life cycle. Retain checkpoint IDs locally for resumption."""
import sys, json, uuid, time, subprocess, re
from pathlib import Path
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r54'))
from online import r,w,require,version,k
import base64,zlib
from r52 import accept as g
require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud' and w.a['username']=='r44qaabf396','QA only')
g.file=root/'target/r56-gpu.json'
g.state=json.loads(g.file.read_text()) if g.file.exists() else dict(name='r56-'+uuid.uuid4().hex[:10])
g.name=g.state['name']
g.version=version(r.gpu)
require(re.fullmatch('r56-[0-9a-f]{10}',g.name) and not g.state.get('restored'),'trial scope')
with w.login(w.a) as s:
    s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
    require(w.read(s)['status']=='stopped','original workspace active')
    for mode in sys.argv[1:]:
        print(mode,flush=True)
        if mode in ('grant','close'):
            admin,=[a for a,roles in g.p.cloud['accounts']() if a['username']=='r8-admin' and 'admin' in roles]
            with g.p.login(admin) as op:
                (g.grant if mode=='grant' else g.close)(s,op)
        elif mode=='browser':
            subprocess.run([sys.executable,'-IBu','scripts/review/r55/browser.py','--gpu','--require-link'],check=True)
        elif mode=='create':g.create(s)
        elif mode in ('install','verify'):
            for _ in range(120):
                b=g.ws(s)
                require(b['id']==g.state['build'] and b['status']!='failed' and b['template_version_id']==g.version,'build drift')
                if b['status']=='running' and any(a['status']=='connected' for res in b['resources'] for a in res.get('agents') or []):break
                time.sleep(2)
            else:raise SystemExit('timeout')
            pod,=g.pods()
            uid=pod['metadata']['uid']
            if mode=='install':g.save(first_pod=uid)
            else:require(g.state['first_pod']!=uid,'same pod')
            probe=(root/'scripts/operations/r54/probe.py').read_bytes()
            code=base64.b64encode(zlib.compress(probe)).decode()
            cmd=f"""python -B -c "import base64,zlib;exec(zlib.decompress(base64.b64decode('{code}')))" {mode} 1"""
            g.terminal(s,cmd,'R54_PASS_'+mode)
        elif mode=='pip':
            g.terminal(s,"test -n \"$VIRTUAL_ENV\" && pip install boltons==24.0.0 python-slugify==8.0.4 && python -c 'import boltons,slugify,torch;assert torch.cuda.is_available();print(\"R56_IMPORTED\")'",'R56_IMPORTED')
        elif mode=='status':g.status(s)
        elif mode in ('train','reload','stop','start','clean','delete'):g.run(s,mode)
        else:raise SystemExit('unknown mode')
