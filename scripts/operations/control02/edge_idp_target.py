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
hits=[]
for r in routes:
    for m in r.get('match',[]):
        if m.get('remote_ip',{}).get('ranges')==['172.20.242.0/26']:
            if m['host']!=['idp.lab.apple1ab.site'] or not all(path.startswith('/realms/lab-candidate/') for path in m['path']):
                raise SystemExit('scope drift')
            hits.extend(m['method'])
            m['remote_ip']['ranges']=['172.20.224.192/26']
if hits!=['GET','POST']:
    raise SystemExit('route drift')
new=p.with_suffix('.candidate')
old=p.with_suffix('.pre-local')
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
