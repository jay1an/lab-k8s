"""Rehearse current public host routes over loopback on 02. No production TLS material."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

root=Path('/etc/lab-portal')
site=Path('/opt/lab-portal/releases/lab-candidate-ui-r24/site')
domain='.lab.apple1ab.site'
coder,cloud,idp,wild=[h+domain for h in ('coder','cloud','idp','*.apps')]
hosts={coder,cloud,idp,wild}
allowed={'192.168.1.205/32','192.168.1.0/24','100.64.0.0/10'}
upstreams={'172.21.250.20:3000','172.21.250.21:8080','172.21.250.22:8099',
           '172.21.250.23:8080','172.21.145.177:8080'}


def check(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def candidate(cfg):
    server=copy.deepcopy(cfg['apps']['http']['servers']['private'])
    check(server['listen']==['192.168.1.205:443'] and server['automatic_https']=={'disable':True},
          'unexpected listener')
    server['listen']=['127.0.0.1:18443']
    server['tls_connection_policies']=[{}]
    routes=[]
    targets=set()
    for rule in server['routes']:
        matches=rule.get('match',[])
        if not matches:
            check(rule['handle'][0]['handler']=='static_response','unexpected catch-all')
            routes.append(rule)
            continue
        m,=matches
        if not set(m.get('host',[])) & hosts:
            continue
        check(len(m['host'])==1,'mixed route')
        if 'file' in m:
            check(m['file']['root']==str(site),'unknown asset matcher')
            m['file']['root']='site'
        source=m.get('remote_ip',{}).get('ranges')
        if source:
            if m['host']==[idp] and source in (['172.30.10.4/32'],['172.20.242.0/26']):
                continue
            check(set(source)==allowed,'source ranges changed')
            m['remote_ip']['ranges']=['127.0.0.1/32']
        for h in rule['handle']:
            if h['handler']=='reverse_proxy':
                check(source,'unguarded proxy')
                targets.update(v['dial'] for v in h['upstreams'])
            if h['handler']=='file_server':
                check(source and h['root']==str(site),'unknown web root')
                h['root']='site'
        routes.append(rule)
    check(targets==upstreams and len(routes)==16,'unexpected host or backend set')
    server['routes']=routes
    tls={'certificates':{'load_files':[{'certificate':'trial.crt','key':'trial.key'}]}}
    return {'admin':{'disabled':True},'apps':{'http':{'servers':{'private':server}},'tls':tls}}


def export():
    check(os.geteuid()==0 and socket.gethostname()=='lab-control-01' and not sys.stdout.isatty(),'01 pipe only')
    payload=json.dumps(candidate(json.loads((root/'caddy.json').read_text()))).encode()
    check(not any(s in payload for s in (b'PRIVATE KEY',b'/etc/',b'/opt/',b'/var/')),'absolute dependency')
    with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as tar:
        item=tarfile.TarInfo('trial.json')
        item.size=len(payload)
        tar.addfile(item,io.BytesIO(payload))
        tar.dereference=True
        tar.add(root/'caddy',arcname='caddy',recursive=False)
        for path in sorted(site.rglob('*')):
            check(not path.is_symlink(),'unexpected link')
            if path.is_file():
                check(path.suffix in ('.css','.js','.json','.ttf','.woff','.woff2'),'unexpected asset')
                tar.add(path,arcname=str(path.relative_to(site.parent)),recursive=False)


def request(host,path,deny=False,live=False):
    routing=['--resolve',host+':443:192.168.1.205'] if live else ['--connect-to',host+':443:127.0.0.1:18443','--cacert','trial.crt',
                             '--interface','127.0.0.2' if deny else '127.0.0.1']
    cmd=['curl','--noproxy','*','--silent','--max-time','10',*routing,'-o','response',
         '-w','%{http_code}','https://'+host+path]
    status=int(subprocess.check_output(cmd))
    return status,Path('response').read_bytes()


def probe():
    check(os.geteuid()!=0 and socket.gethostname()=='lab-control-02','02 unprivileged only')
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='lab-edge-') as d:
        os.chdir(d)
        os.environ.update(HOME=d,XDG_CONFIG_HOME=d,XDG_DATA_HOME=d)
        with tarfile.open(fileobj=sys.stdin.buffer,mode='r|') as tar:
            for member in tar:
                p=Path(member.name)
                check(member.isfile() and not p.is_absolute() and '..' not in p.parts and
                      (p.parts[0]=='site' or member.name in ('trial.json','caddy')),'invalid input')
                p.parent.mkdir(exist_ok=True,parents=True)
                with p.open('xb') as f:
                    import shutil
                    shutil.copyfileobj(tar.extractfile(member),f)
        Path('caddy').chmod(0o700)
        subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1',
                        '-nodes','-keyout','trial.key','-out','trial.crt','-days','1','-subj','/CN='+coder,
                        '-addext','subjectAltName='+','.join('DNS:'+h for h in sorted(hosts))],
                       check=True,stderr=subprocess.DEVNULL)
        with subprocess.Popen(['./caddy','run','--config','trial.json'],stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as server:
            try:
                for _ in range(50):
                    check(server.poll() is None,'Caddy exited')
                    try:
                        with socket.create_connection(('127.0.0.1',18443),timeout=.5):
                            break
                    except OSError:
                        time.sleep(.1)
                for host,path in [(coder,'/lab/'),(coder,'/healthz'),(coder,'/assets/index-qvI9HJFv.js'),
                                  (coder,'/assets/index-9dyBvm7O.css'),(coder,'/api/v2/lab/platform/me'),
                                  (idp,'/realms/lab-candidate/.well-known/openid-configuration'),
                                  (cloud,'/status.php'),(cloud,'/login'),(cloud,'/ocs/v2.php/cloud/user'),
                                  ('probe.apps'+domain,'/')]:
                    code,body=request(host,path)
                    expected,reference=request(host,path,live=True)
                    print(host,path,code,'01',expected,flush=True)
                    check(code==expected and code<500,'HTTP mismatch')
                    if path.startswith(('/assets/','/lab/','/status.php','/realms/')):
                        check(hashlib.sha256(body).digest()==hashlib.sha256(reference).digest(),'body mismatch')
                for host,path in [(coder,'/lab/'),(cloud,'/status.php'),(idp,'/realms/lab-candidate/.well-known/openid-configuration')]:
                    check(request(host,path,deny=True)[0] in (403,404),'unapproved source reached upstream')
                print('PASS 02 loopback parity and source denials. Ephemeral test certificate only.')
            finally:
                server.terminate()
                server.wait(timeout=15)


if __name__=='__main__':
    if sys.argv[1:]==['--export']:
        export()
    elif sys.argv[1:]==['--probe']:
        probe()
    elif len(sys.argv)==2:
        remote=shlex.join(['/usr/bin/python3','-IB','-c',Path(__file__).read_text(),'--probe'])
        with subprocess.Popen(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),'--export'],
                              stdout=subprocess.PIPE) as src:
            with src.stdout:
                result=subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-S',sys.argv[1],
                                       'jay1an@192.168.1.206',remote],stdin=src.stdout)
            check(src.wait()==result.returncode==0,'edge trial failed')
    else:
        raise SystemExit('supply temporary SSH socket')
