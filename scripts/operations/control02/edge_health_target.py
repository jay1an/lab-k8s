"""02 only. Preserve OIDC endpoints and verbs, use the local platform pod block."""
import json
import os
from pathlib import Path
import subprocess

if os.uname().nodename!='lab-control-02':
    raise SystemExit(1)
p=Path('/opt/lab-edge/caddy.json')
cfg=json.loads(p.read_bytes())
routes=cfg['apps']['http']['servers']['private']['routes']

def health(routes):
    route=next(x for x in routes if x.get('match',[{}])[0].get('host')==['coder.lab.apple1ab.site']
               and x['handle'][0].get('upstreams')==[{'dial':'172.21.250.20:3000'}])
    routes.insert(0,{'match':[{'host':['coder.lab.apple1ab.site'],'path':['/healthz'],'method':['GET','HEAD'],
                              'remote_ip':{'ranges':['172.20.224.192/26']}}],
                     'terminal':True,'handle':route['handle']})


if len(routes)!=18 or sum(1 for r in routes for m in r.get('match',[]) if m.get('remote_ip',{}).get('ranges')==['172.20.224.192/26'])!=2:
    raise SystemExit('route drift')
health(routes)
new=p.with_suffix('.candidate')
old=p.with_suffix('.pre-health')
with new.open('x') as f:
    json.dump(cfg,f)
new.chmod(0o644)
subprocess.run(['runuser','-u','lab-edge','--','/opt/lab-edge/caddy','validate','--config',str(new)],check=True)
os.link(p,old)
new.replace(p)
try:
    subprocess.run(['systemctl','restart','lab-edge'],check=True)
except BaseException:
    old.replace(p)
    subprocess.run(['systemctl','restart','lab-edge'],check=True)
    raise
