"""01 operator: inventory production dependencies and stage 02 without moving writers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shlex
import subprocess
import tempfile

here = Path(__file__).resolve().parent
stage = runpy.run_path(str(here/'stage.py'))
target = runpy.run_path(str(here/'cloud_runtime_target.py'))
require = stage['require']


def inventory():
    require(os.geteuid()==0 and os.uname().nodename=='lab-control-01','unexpected operator')
    home = Path('/opt/research-archive')
    containers = json.loads(subprocess.check_output(
        ['/usr/bin/docker','inspect','ra-app','ra-db','ra-web','ra-redis']))
    for item in containers:
        ref = 'docker.io/library/'+item['Config']['Image']
        require(item['Id'] and item['State']['Running'] and
                item['Image']==target['images'][ref][0],'source image or state changed')
    mounts = {m['Destination']:m for m in containers[0]['Mounts']}
    for name, source, writable in [('/datasets','datasets',False),('/models','models',False),
                                   ('/archive-store','research-archive',True)]:
        m = mounts[name]
        require(m['Source']=='/mnt/nas/'+source and m['RW']==writable,'unexpected bind')
    archive = mounts['/archive-ro']
    root = Path('/mnt/nas/research-archive')
    path = Path(archive['Source'])
    require(not archive['RW'] and path.is_relative_to('/mnt/nas') and path.resolve()==path
            and path != Path('/mnt/nas'), 'unexpected archive bind')
    known = {root:'archive root',root/'archive':'archive',root/'review':'review',root/'inbox':'inbox'}
    print('Archive read-only source category',known.get(path,'other NAS subtree'))
    for item in containers:
        env = {s.partition('=')[0] for s in item['Config']['Env']}
        print(item['Name'],'DB/cache env keys',sorted(env.intersection({
              'POSTGRES_PASSWORD','POSTGRES_USER','POSTGRES_DB','POSTGRES_HOST','REDIS_HOST',
              'REDIS_HOST_PASSWORD','REDIS_HOST_PORT','POSTGRES_PASSWORD_FILE','REDIS_HOST_PASSWORD_FILE'})),
              'healthcheck',bool(item['Config'].get('Healthcheck')))
    for name in ('archive-watch','backup','verify-archive','security-report'):
        data=(home/'scripts'/(name+'.sh')).read_bytes()
        text=data.decode()
        print(name,hashlib.sha256(data).hexdigest()[:16],'static references')
        for n,line in enumerate(text.splitlines(),1):
            keys = re.findall(r'\b(?:docker|compose|exec|ra-app|ra-db|ra-web|ra-redis|pg_dump(?:all)?|'
                              r'psql|occ|config|rsync|tar|nextcloud-data|archive-store|volumes|'
                              r'files:scan|groupfolders:scan|maintenance:mode|config:system:get|'
                              r'cron\.php|curl|backup|restart|stop|start|inspect|cp|redis-cli)\b',line)
            if keys and any(word in keys for word in ('docker','compose','occ','pg_dump','pg_dumpall',
                    'psql','rsync','tar','cron.php','curl','redis-cli','volumes','ra-app','ra-db')):
                print(n, ' '.join(keys[:14]))
    print('Cron references',sum(1 for folder in ['/etc/cron.d','/var/spool/cron/crontabs']
        for f in Path(folder).glob('*') if f.is_file() and not f.is_symlink()
        and re.search(rb'ra-app|research-archive|nextcloud',f.read_bytes())))
    for unit in ['lab-library-r45']+['research-archive-'+x for x in ('watch','backup','verify','security')]:
        state=subprocess.check_output(['systemctl','show',unit+'.service','-p','Result','--value'],text=True)
        print(unit,state.strip())
    print('PASS 1/3 inventory on 01. No production changes.',flush=True)


def probe():
    name = 'cloud-image-check-'+secrets.token_hex(4)
    cmds = {'app':['php','-v'],'db':['postgres','-V'],'redis':['redis-server','--version'],
            'web':['nginx','-v']}
    containers = []
    for ref,(root,digest,role) in target['images'].items():
        containers.append(dict(name=role,image=target['alias'](role,digest),imagePullPolicy='Never',
            command=cmds[role],securityContext={'allowPrivilegeEscalation':False,
            'readOnlyRootFilesystem':True,'capabilities':{'drop':['ALL']}}))
    pod = {'apiVersion':'v1','kind':'Pod','metadata':{'name':name},'spec':{
        'restartPolicy':'Never','activeDeadlineSeconds':95,'automountServiceAccountToken':False,
        'enableServiceLinks':False,'containers':containers, 'terminationGracePeriodSeconds':2,
        'nodeSelector':{'kubernetes.io/hostname':'lab-control-02'},
        'tolerations':runpy.run_path(str(here/'move.py'))['tol'],
        'securityContext':{'runAsNonRoot':True,'runAsUser':99,'runAsGroup':99,
                           'seccompProfile':{'type':'RuntimeDefault'}}}}
    return pod


def validate(apply):
    stage['preflight']()
    k = ['kubectl','-n','default']
    pod = probe()
    encoded = json.dumps(pod).encode()
    subprocess.run(k+['create','--dry-run=server','-f','-'],input=encoded,check=True)
    if not apply:
        print('Preflight only')
        return
    subprocess.run(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),'--inventory'],check=True)
    cmd = shlex.join(['sudo','-n','/usr/bin/python3','-IB','-c',
                      (here/'cloud_runtime_target.py').read_text()])
    print('2/3 Connecting to 02. Enter the SSH password for jay1an@192.168.1.206 when prompted.',flush=True)
    status = subprocess.run(['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
                             'jay1an@192.168.1.206',cmd]).returncode
    require(status!=255, 'SSH connection failed or expired. Wait for the shell prompt before retrying --apply.')
    require(status==0,'02 staging incomplete')
    print('3/3 Running four offline image checks on 02.',flush=True)
    name = pod['metadata']['name']
    subprocess.run(k+['create','-f','-'],input=encoded,check=True)
    try:
        code = subprocess.run(k+['wait','--for=jsonpath={.status.phase}=Succeeded',
                                'pod/'+name,'--timeout=85s']).returncode
        obj = json.loads(subprocess.check_output(k+['get','pod',name,'-o','json']))
        statuses = obj['status'].get('containerStatuses',[])
        for c in statuses:
            state = next(iter(c['state'].values()))
            print(c['name'],state.get('reason','pending'),state.get('exitCode'))
        require(not code and len(statuses)==4 and obj['spec']['nodeName']=='lab-control-02' and
                all(c['state'].get('terminated',{}).get('exitCode')==0 for c in statuses),
                'image execution failed')
    finally:
        subprocess.run(k+['delete','pod',name,'--timeout=45s'],check=True)
    print('PASS 02 four offline images. No production switch or new writer.')


if __name__=='__main__':
    mode=argparse.ArgumentParser()
    options=mode.add_mutually_exclusive_group()
    options.add_argument('--apply',action='store_true')
    options.add_argument('--inventory',action='store_true')
    args=mode.parse_args()
    try:
        inventory() if args.inventory else validate(args.apply)
    except Exception as exc:
        raise SystemExit(str(exc) if type(exc)==RuntimeError else type(exc).__name__) from None
