"""Restricted, short-lived 02 Kubernetes rehearsal, never bind a writable production volume."""
import argparse
import contextlib
import shlex
import shutil
import resource
import http.client
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import select
import subprocess
import tarfile
import tempfile
import time

here=Path(__file__).resolve().parent
cluster=runpy.run_path(str(here/'cloud_cluster.py'))
state=runpy.run_path(str(here/'cloud_state.py'))
source=runpy.run_path(str(here/'cloud_trial.py'))
web={'__name__':'isolated'}
exec(source['remote_script'](True),web)
check,k,ns=cluster['check'],cluster['k'],cluster['ns']
kubectl=['kubectl','-n',ns]
fixture = b'''<?php
$db = new PDO('pgsql:host=/trial/socket;dbname=postgres','postgres','');
$r = new Redis();
$r->connect('127.0.0.1',6379,3);
$r->set('probe','ok',20);
echo json_encode([$db->query('select 42')->fetchColumn(),$r->get('probe')]);
'''


def pod_spec(name, real):
    spec=cluster['probe'](name)
    pod=spec['spec']
    pod['activeDeadlineSeconds']=780
    pod['terminationGracePeriodSeconds']=8
    pod['volumes']=[v for v in pod['volumes'] if v['name'] in ('datasets','models')]
    mounts=[v for v in pod['containers'][0]['volumeMounts'] if v['name'] in ('datasets','models')]
    spec['metadata']['labels']['app']='cloud-kube-trial'
    pod['containers']=[]
    def ram(key,size):
        pod['volumes'].append({'name':key,'emptyDir':{'medium':'Memory','sizeLimit':size}})
    def mount(key,path,ro=False):
        return dict(name=key,mountPath=path,readOnly=ro)
    for key,size in [('socket','4Mi'),('db','512Mi'),('html','1200Mi'),('store','850Mi')]:
        ram(key,size)
    def container(role,uid,script,extra,mem):
        key=role+'-tmp'
        ram(key,'80Mi')
        pod['containers'].append({
            'name':role,'image':cluster['images'][role],'imagePullPolicy':'Never',
            'securityContext':dict(cluster['security'],runAsUser=uid,runAsGroup=uid),
            'volumeMounts':[mount(key,'/tmp')]+extra,
            'resources':{'requests':{'memory':'64Mi','cpu':'20m'},'limits':{'memory':mem}},
            'command':['/bin/sh','-ec',script]})
    db=web['db_script'].replace('seq 1 360','seq 1 720')
    if not real:
        db=db[:db.index('echo restore')]+'touch /trial/counts\n'+db[db.index('for i in $(seq'):]
    container('db',70,'while [ ! -e /trial/input ]; do sleep 1; done\n'+db,
              [mount('db','/trial'),mount('socket','/trial/socket')],'800Mi')
    container('redis',999,"exec redis-server --bind 127.0.0.1 --port 6379 --dir /tmp --save '' --appendonly no",[],'160Mi')
    apache = """while [ ! -e /tmp/start ]; do sleep 1; done
export PGHOST=/trial/socket
cat >/tmp/apache.conf <<'END_CONF'
"""+web['apache_conf']+"END_CONF\nexec /usr/sbin/apache2 -DFOREGROUND -f /tmp/apache.conf"
    container('app',99,apache,mounts+[mount('socket','/trial/socket',True),
              mount('html','/var/www/html'),mount('store','/archive-store')],'3200Mi')
    container('web',101,"cat >/tmp/nginx.conf <<'END_CONF'\n"+web['proxy_conf']+
              "END_CONF\nexec nginx -c /tmp/nginx.conf",[],'192Mi')
    return spec


def execute(name,role,args,data=None,timeout=100):
    cmd=kubectl+['exec']+(['-i'] if data is not None else [])+[name,'-c',role,'--',*args]
    p=subprocess.run(cmd,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    if p.returncode:
        print(role,'command failed',web['diagnostic'](p.stderr+p.stdout),flush=True)
        raise RuntimeError('Kubernetes execution failed in '+role)
    return p.stdout


@contextlib.contextmanager
def forward(name):
    with subprocess.Popen(kubectl+['port-forward','--address=127.0.0.1','pod/'+name,':8080'],
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as p:
        try:
            check(select.select([p.stdout],[],[],15)[0],'forwarding timeout')
            match=re.match(rb'Forwarding from 127\.0\.0\.1:(\d+)',p.stdout.readline())
            check(match,'forward failed')
            port=int(match[1])
            yield lambda:http.client.HTTPConnection('127.0.0.1',port,timeout=25)
        finally:
            p.terminate()
            p.wait(timeout=10)


def check_http(connect, real, after=None):
    for attempt in range(16):
        conn=connect()
        try:
            conn.request('GET','/status.php',headers={'Host':web['host']})
            response=conn.getresponse()
            raw=response.read()
            if response.status==200:
                break
        except OSError:
            pass
        finally:
            conn.close()
        time.sleep(1)
    else:
        raise RuntimeError('proxy did not become ready')
    result=json.loads(raw)
    if real:
        check(result['versionstring']=='34.0.6' and result['installed'] and
              not result['maintenance'] and not result['needsDbUpgrade'],'status failed')
        web['signed_checks'](runpy.run_path(str(here/'cloud_accept.py'))['authorize'],connect,after)
    else:
        check(result in ([42,'ok'],['42','ok']),'fixture mismatch')
    print('PASS Kubernetes nginx, Apache PHP, PG16 socket and Redis',flush=True)


def stream_tree(name, folder, dest):
    with subprocess.Popen(kubectl+['exec','-i',name,'-c','app','--','tar','--no-same-owner',
                          '--no-same-permissions','-C',dest,'-xf','-'],stdin=subprocess.PIPE,
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as p:
        with p.stdin, tarfile.open(fileobj=p.stdin,mode='w|',bufsize=1024*1024) as archive:
            for path in folder.iterdir():
                archive.add(path,arcname=path.name)
        check(p.wait(timeout=90)==0,'archive transfer failed')


def populate(name,tmp,candidate=None):
    if tmp and candidate and 'transfer' in candidate:
        candidate['transfer'](name,(tmp/'db').read_bytes())
    else:
        execute(name,'db',['sh','-ec','umask 077; cat > /trial/staged; mv /trial/staged /trial/input'],
                (tmp/'db').read_bytes() if tmp else b'fixture')
    if tmp:
        print('Streaming verified application and restored files into temporary RAM volumes',flush=True)
        stream_tree(name,tmp/'_data','/var/www/html')
        stream_tree(name,tmp/'store','/archive-store')
    else:
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/'status.php').write_bytes(fixture)
            (root/'sample').write_bytes(os.urandom(2*1024**2))
            stream_tree(name,root,'/var/www/html')
            execute(name,'app',['sh','-ec','test "$(wc -c < /var/www/html/sample)" = 2097152'])
    counts=execute(name,'db',['sh','-ec',"""for i in $(seq 1 60); do
      if test -f /trial/counts; then cat /trial/counts; exit 0; fi; sleep 1; done; exit 1"""])
    if tmp:
        expected=(candidate or {}).get('counts',[145,5,16,31,560])
        check([int(n) for n in counts.split()]==expected,'restored DB counts differ')
        print('PASS real database counts',expected,flush=True)
    if candidate and 'before_start' in candidate:
        candidate['before_start'](name)
    execute(name,'app',['touch','/tmp/start'])
    with forward(name) as connect:
        check_http(connect,bool(tmp),candidate['upload'] if candidate else None)


def trial(tmp=None,candidate=None):
    name='cloud-kube-'+secrets.token_hex(4)
    policy={'podSelector':{'matchLabels':{'app':'cloud-kube-trial'}},'policyTypes':['Egress'],
            'egress':[{'to':[{'ipBlock':{'cidr':'192.168.1.205/32'}}],
                       'ports':[{'protocol':'TCP','port':443}]}]}
    cluster['ensure']('NetworkPolicy','cloud-kube-trial',policy,'networking.k8s.io/v1')
    pod=pod_spec(name,bool(tmp))
    if candidate:
        candidate['prepare'](pod)
    k('create','-f','-',stdin=json.dumps(pod))
    print('Created restricted temporary pod',name,flush=True)
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=60s')
        populate(name,tmp,candidate)
    except BaseException:
        state=json.loads(k('get','pod',name,'-o','json'))['status']
        for status in state.get('containerStatuses',[]):
            detail=next(iter(status['state'].values()))
            print(status['name'],detail.get('reason','running'),detail.get('exitCode',''))
        raise
    finally:
        try:
            subprocess.run(kubectl+['exec',name,'-c','db','--','touch','/trial/stop'],
                           timeout=15,capture_output=True)
        finally:
            k('delete','pod',name,'--timeout=60s')
        print('Removed temporary pod',flush=True)


def state_volume(role):
    uid,size=state['roles'][role]
    claim='lab-cloud-'+role+'-state-02'
    _,pv,pvc=cluster['volume']('data')
    for spec in (pv,pvc):
        spec['accessModes']=['ReadWriteOnce']
    pv['capacity']={'storage':size}
    pv['local']={'path':str(state['base']/role)}
    pv['claimRef']['name']=claim
    pvc['resources']['requests']={'storage':size}
    pvc['volumeName']=claim
    return claim,pv,pvc


def prepare_state():
    cluster['test_paths']()
    cmd=shlex.join(['sudo','-n','/usr/bin/python3','-IB','-c',(here/'cloud_state.py').read_text()])
    print('Preparing empty application and database directories via SSH on 02',flush=True)
    check(subprocess.run(['ssh','-T','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
                          'jay1an@192.168.1.206',cmd]).returncode==0,'02 state preparation incomplete')
    name='cloud-state-check-'+secrets.token_hex(4)
    pod=cluster['probe'](name)
    spec=pod['spec']
    pod['metadata']['labels']={'app':'cloud-state-check'}
    spec['containers']=[]
    spec['volumes']=[]
    for role,(uid,_) in state['roles'].items():
        claim,pv,pvc=state_volume(role)
        cluster['ensure']('PersistentVolume',claim,pv)
        cluster['ensure']('PersistentVolumeClaim',claim,pvc)
        k('wait','--for=jsonpath={.status.phase}=Bound','pvc/'+claim,'--timeout=40s')
        spec['volumes'].append({'name':role,'persistentVolumeClaim':{'claimName':claim}})
        spec['containers'].append({'name':role,'image':cluster['images'][role],'imagePullPolicy':'Never',
            'securityContext':dict(cluster['security'],runAsUser=uid,runAsGroup=uid),
            'volumeMounts':[{'name':role,'mountPath':'/state'}],
            'command':['sh','-ec','''
test -z "$(ls -A /state)"
umask 077
f=$(mktemp /state/.check.XXXXXXXX)
trap 'rm -f "$f"' EXIT
echo check > "$f"
test "$(cat "$f")" = check
''']})
    k('create','-f','-',stdin=json.dumps(pod))
    try:
        k('wait','--for=jsonpath={.status.phase}=Succeeded','pod/'+name,'--timeout=60s')
        print('PASS independent local volumes with actual service UIDs',flush=True)
    finally:
        k('delete','pod',name,'--timeout=40s')


def restored(candidate=None):
    check(os.getuid()==1000 and os.uname().nodename=='lab-control-01','use operator account on 01')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    check(subprocess.check_output(['findmnt','-n','-T','/dev/shm','-o','FSTYPE']).strip()==b'tmpfs'
          and shutil.disk_usage('/dev/shm').free>4096*1024**2 and
          not Path('/proc/swaps').read_text().splitlines()[1:], 'RAM workspace unavailable')
    print('01 sudo required to read verified encrypted snapshots',flush=True)
    with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='cloud-lab-') as folder:
        tmp=Path(folder)
        with subprocess.Popen(['sudo','/usr/bin/python3','-IB',str(here/'cloud_trial.py'),'--send'],
                              stdout=subprocess.PIPE) as p:
            web['receive'](p.stdout,tmp)
            check(p.wait()==0,'incomplete backup')
        web['unpack'](tmp/'app',tmp,{'_data'})
        store=tmp/'store'
        store.mkdir()
        check(web['unpack'](tmp/'files',store,{'nextcloud-data','archive','inbox','review','manifests'})==565,
              'file count mismatch')
        with (tmp/'_data/config/zzzzzz-lab-recovery.config.php').open('x') as f:
            f.write(candidate['config'] if candidate else web['override']+web['cache_config'])
        trial(tmp,candidate)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--backup',action='store_true')
    parser.add_argument('--prepare',action='store_true',help='prepare empty state volumes and test backup in RAM')
    args=parser.parse_args()
    cluster['m']['stage']['preflight']()
    cluster['setup']()
    if args.prepare:
        prepare_state()
    if args.backup or args.prepare:
        try:
            restored()
        except Exception as exc:
            import traceback
            frame=traceback.extract_tb(exc.__traceback__)[-1]
            detail=str(exc) if type(exc)==RuntimeError else type(exc).__name__
            raise SystemExit(f'Incomplete: {frame.name} {frame.lineno} {detail}') from None
        print('PASS isolated Kubernetes backup rehearsal, no cutover')
    else:
        trial()
