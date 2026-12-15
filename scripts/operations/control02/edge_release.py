"""Build a narrow 02 gateway from the live 01 routes and stream it over pinned SSH."""
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tarfile

here=Path(__file__).resolve().parent
e=runpy.run_path(str(here/'edge_trial.py'))
check=e['check']
addr='192.168.1.206'
base=Path('/opt/lab-edge')
tls=Path('/var/lib/lab-edge-tls/live')



def health(routes):
    route=next(x for x in routes if x.get('match',[{}])[0].get('host')==['coder.lab.apple1ab.site']
               and x['handle'][0].get('upstreams')==[{'dial':'172.21.250.20:3000'}])
    routes.insert(0,{'match':[{'host':['coder.lab.apple1ab.site'],'path':['/healthz'],'method':['GET','HEAD'],
                              'remote_ip':{'ranges':['172.20.224.192/26']}}],
                     'terminal':True,'handle':route['handle']})


def config(cfg):
    obj=e['candidate'](cfg)
    server=obj['apps']['http']['servers']['private']
    server['listen']=[addr+':443']
    for rule in server['routes']:
        for match in rule.get('match',[]):
            if 'remote_ip' in match:
                check(match['remote_ip']['ranges']==['127.0.0.1/32'],'source drift')
                match['remote_ip']['ranges']=sorted(e['allowed'])
            if 'file' in match:
                match['file']['root']=str(base/'site')
        for handle in rule['handle']:
            if handle['handler']=='file_server':
                handle['root']=str(base/'site')
    # Same two narrow IdP routes as 01 for the 02 platform pod block.
    narrow=cfg['apps']['http']['servers']['private']['routes'][18:20]
    for i,route in enumerate(narrow):
        m,=route['match']
        check(m['host']==[e['idp']] and m['method']==[['GET'],['POST']][i] and
              m['remote_ip']['ranges']==['172.20.242.0/26'] and
              route['handle'][0]['upstreams']==[{'dial':'172.21.250.23:8080'}],'IdP route drift')
        m["remote_ip"]["ranges"]=["172.20.224.192/26"]
    idx=next(i for i,r in enumerate(server['routes']) if r.get('match',[{}])[0].get('host')==[e['idp']])
    server['routes'][idx:idx]=narrow
    health(server['routes'])
    obj['apps']['tls']['certificates']['load_files']=[
        {'certificate':str(tls/(n+'.crt')),'key':str(tls/(n+'.key'))} for n in ('lab','cloud')]
    return obj


def export():
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-01' and not sys.stdout.isatty(),'01 pipe required')
    root=e['root']
    payload=json.dumps(config(json.loads((root/'caddy.json').read_text()))).encode()
    certs=runpy.run_path(str(here/'edge_tls.py'))['bundle']()
    service=Path('/etc/systemd/system/lab-portal-gateway.service').read_text()
    service=service.replace('lab-portal-gateway','lab-edge').replace('/etc/lab-portal/',str(base)+'/')
    check('ExecStart=/opt/lab-edge/caddy run --config /opt/lab-edge/caddy.json' in service,'service drift')
    with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as tar:
        for name,body in [('caddy.json',payload),('lab-edge.service',service.encode()),
                          ('edge_tls.py',(here/'edge_tls.py').read_bytes()),('initial.json',certs)]:
            item=tarfile.TarInfo(name)
            item.size=len(body)
            tar.addfile(item,io.BytesIO(body))
        tar.dereference=True
        tar.add(root/'caddy',arcname='caddy',recursive=False)
        for path in sorted(e['site'].rglob('*')):
            check(not path.is_symlink(),'asset symlink')
            if path.is_file():
                check(path.suffix in ('.css','.js','.json','.ttf','.woff','.woff2'),'unexpected asset')
                tar.add(path,arcname=str(path.relative_to(e['site'].parent)),recursive=False)


if __name__=='__main__':
    if sys.argv[1:]==['--export']:
        export()
    elif len(sys.argv)==3 and sys.argv[1]=='--install':
        cmd=shlex.join(['sudo','-n','/usr/bin/python3','-IB','-c',(here/'edge_install.py').read_text()])
        with subprocess.Popen(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),'--export'],
                              stdout=subprocess.PIPE) as p:
            with p.stdout:
                dst=subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-S',
                                    sys.argv[2],'jay1an@'+addr,cmd],stdin=p.stdout)
            check(p.wait()==dst.returncode==0,'installation failed')
    else:
        raise SystemExit('supply --install SSH_SOCKET')
