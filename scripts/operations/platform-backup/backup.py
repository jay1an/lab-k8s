"""Control node backups. Keep database content, stderr and keys out of logs."""
import argparse
import datetime as dt
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE = Path('/mnt/nas/platform-backup')
PG_HOME = Path('/home/jay1an/.local/share/lab-db-backup')
ETCD_HOME = Path('/var/lib/lab-etcd-backup')
PG_NS = 'lab-candidate-r8'
IMAGE = 'public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42'
DBS = {'coder_candidate_r8': ('users','workspaces','templates','workspace_builds'),
       'keycloak_candidate_r8': ('user_entity','realm','client'),
       'policy_candidate_r8': ('schema_migrations','workspace_bindings','grants')}
K = ['/usr/bin/kubectl','--kubeconfig=/home/jay1an/.kube/config']
TZ = dt.timezone(dt.timedelta(hours=8))
STAMP = '%Y%m%dT%H%M%S%f'
TOOLS = Path('/usr/local/lib/lab-etcd-backup')


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(cmd, data=None, timeout=300, **kwargs):
    p=subprocess.run(cmd, input=data, stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,**kwargs)
    if p.returncode:
        raise RuntimeError(Path(cmd[0]).name+' '+str(cmd[1]).split('=')[0]+' failed ('+str(p.returncode)+')')
    return p.stdout


def check_nas():
    require(BASE.resolve(strict=True)==BASE and BASE.is_dir(),'unexpected NAS directory')
    require(run(['/usr/bin/findmnt','-n','-T',str(BASE),'-o','SOURCE,FSTYPE']).split()==
            [b'192.168.1.201:/nas',b'nfs4'],'NAS unavailable or wrong mount')


def directory(d):
    d.mkdir(mode=0o700,exist_ok=True,parents=True)
    require(d.resolve(strict=True)==d and d.is_dir() and d.stat().st_mode&0o077==0,'private directory required')


def read(path,limit=512*1024*1024):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=limit,'unexpected file')
        data=f.read(limit+1)
        require(len(data)==st.st_size,'file changed')
        return data


def atomic(path, data, replace=False):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            if replace:
                os.replace(tmp,path)
            else:
                os.link(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)


def encrypt(key, label, plain):
    nonce=secrets.token_bytes(12)
    return nonce+AESGCM(key).encrypt(nonce,plain,label.encode())


def decrypt(key, path):
    blob=read(path)
    return AESGCM(key).decrypt(blob[:12],blob[12:],path.name.encode())


def keep(files, kind, now):
    days=set()
    months=set()
    kept=set()
    for path in sorted(files,reverse=True):
        t=dt.datetime.strptime(path.stem,STAMP).replace(tzinfo=TZ)
        age=(now.date()-t.date()).days
        month=(now.year-t.year)*12+now.month-t.month
        if kind=='etcd':
            retain=age<14
        else:
            retain=(now-t<dt.timedelta(days=7) or (age<30 and t.date() not in days)
                    or (month<12 and (t.year,t.month) not in months))
        if retain:
            kept.add(path)
            days.add(t.date())
            months.add((t.year,t.month))
    return kept


def pg_exec(*args):
    return run(K+['-n',PG_NS,'exec','postgres-0','--',*args])


def pg_dump():
    live=json.loads(run(K+['-n',PG_NS,'get','pod','postgres-0','-o','json']))
    require(live['spec']['containers'][0]['image']==IMAGE,'check PostgreSQL version before backup')
    flags=['-U','candidate_bootstrap_admin','--no-password']
    parts={'globals.sql':pg_exec('pg_dumpall',*flags,'--globals-only')}
    require(parts['globals.sql'].count(b'CREATE ROLE ')>=4,'incomplete role list')
    for db in DBS:
        parts[db+'.dump']=pg_exec('pg_dump',*flags,'--format=custom','--lock-wait-timeout=30s',db)
        require(parts[db+'.dump'].startswith(b'PGDMP'),'invalid database dump')
    parts['manifest.json']=json.dumps({n:hashlib.sha256(v).hexdigest() for n,v in parts.items()}).encode()
    out=io.BytesIO()
    with tarfile.open(fileobj=out,mode='w') as tar:
        for name,body in parts.items():
            entry=tarfile.TarInfo(name)
            entry.size=len(body)
            entry.mode=0o600
            tar.addfile(entry,io.BytesIO(body))
    return out.getvalue()


def pg_parts(payload):
    names={'globals.sql','manifest.json',*(db+'.dump' for db in DBS)}
    with tarfile.open(fileobj=io.BytesIO(payload),mode='r:') as tar:
        require(sorted(tar.getnames())==sorted(names),'unexpected PG archive members')
        parts={m.name:tar.extractfile(m).read() for m in tar if m.isfile()}
    manifest=json.loads(parts.pop('manifest.json'))
    require(manifest=={n:hashlib.sha256(v).hexdigest() for n,v in parts.items()},'checksum failure')
    return parts


def pg_restore(payload, target='lab-control-01', pull=False):
    require(target in ('lab-control-01','lab-control-02'),'unexpected restore target')
    if target=='lab-control-02':
        node=json.loads(run(K+['get','node',target,'-o','json']))
        require(node['status']['nodeInfo']['machineID']=='06ad7c7d67d14b999bf0a196f0142435'
                and {'type':'InternalIP','address':'192.168.1.206'} in node['status']['addresses'],
                'unexpected target identity')
    parts=pg_parts(payload)
    name='pg-restore-'+secrets.token_hex(6)
    labels={'lab.example/restore-test':name}
    # No service, service-account token, host paths or production PVCs. Local socket only.
    pod={'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'labels':labels},
         'spec':{'nodeSelector':{'kubernetes.io/hostname':target},
                 'tolerations':[{'key':'node-role.kubernetes.io/control-plane','operator':'Exists','effect':'NoSchedule'}],
                 'automountServiceAccountToken':False,'enableServiceLinks':False,'activeDeadlineSeconds':900,
                 'restartPolicy':'Never','terminationGracePeriodSeconds':3,
                 'securityContext':{'fsGroup':999,'runAsUser':999,'runAsGroup':999,'runAsNonRoot':True,
                                    'seccompProfile':{'type':'RuntimeDefault'}},
                 'containers':[{'name':'verify','image':IMAGE,'imagePullPolicy':'Never','command':['sleep','890'],
                                'resources':{'requests':{'memory':'128Mi','cpu':'50m'},'limits':{'memory':'1Gi','cpu':'2'}},
                                'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,
                                                   'capabilities':{'drop':['ALL']}},
                                'volumeMounts':[{'name':'isolated','mountPath':'/tmp'}]}],
                 'volumes':[{'name':'isolated','emptyDir':{'medium':'Memory','sizeLimit':'640Mi'}}]}}
    if target=='lab-control-02':
        pod['spec']['tolerations']=[
            {'key':'node.kubernetes.io/unschedulable','operator':'Exists','effect':'NoSchedule'},
            {'key':'lab.example/reserved','operator':'Equal','value':'pending','effect':'NoSchedule'}]
        if pull:
            pod['spec']['containers'][0]['imagePullPolicy']='IfNotPresent'
    policy={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':name},
            'spec':{'podSelector':{'matchLabels':labels},'policyTypes':['Ingress','Egress'],'ingress':[],'egress':[]}}
    k=K+['-n',PG_NS]
    def execute(*args,data=None):
        return run(k+['exec','-i',name,'--','env','PGHOST=/tmp','PGUSER=restore_operator',*args],data)
    created=False
    run(k+['create','-f','-'],json.dumps(policy).encode())
    try:
        run(k+['create','-f','-'],json.dumps(pod).encode())
        created=True
        run(k+['wait','--for=condition=Ready','pod/'+name,'--timeout=75s'])
        actual=run(k+['get','pod',name,'-o','jsonpath={.spec.nodeName}']).decode()
        require(actual==target,'restore landed on unexpected node')
        print('Isolated PostgreSQL test on',actual,flush=True)
        execute('initdb','-D','/tmp/db','-U','restore_operator','--locale=en_US.utf8','--auth-local=trust','--auth-host=reject')
        execute('pg_ctl','-D','/tmp/db','-l','/tmp/pg.log','-o',"-c listen_addresses='' -k /tmp -c shared_buffers=32MB",'-w','start')
        execute('psql','-X','-v','ON_ERROR_STOP=1','-d','postgres',data=parts['globals.sql'])
        for db,tables in DBS.items():
            execute('pg_restore','--exit-on-error','--create','-d','postgres',data=parts[db+'.dump'])
            sql='SELECT '+','.join('(SELECT count(*) FROM '+t+')' for t in tables)
            counts=execute('psql','-XAt','-v','ON_ERROR_STOP=1','-d',db,'-c',sql).decode().strip()
            require(int(counts.split('|')[0])>0,'empty restored database')
            print('RESTORED',db,dict(zip(tables,map(int,counts.split('|')))),flush=True)
        execute('pg_ctl','-D','/tmp/db','-m','fast','-w','stop')
    finally:
        if created:
            run(k+['delete','pod',name,'--ignore-not-found','--timeout=90s'])
        run(k+['delete','networkpolicy',name,'--ignore-not-found'])


def cycle(kind, action):
    os.umask(0o077)
    home=ETCD_HOME if kind=='etcd' else PG_HOME
    require(os.geteuid()==(0 if kind=='etcd' else 1000),'wrong service identity')
    directory(home)
    with (home/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        check_nas()
        dest=BASE/('lab-'+kind+'-v1')
        directory(dest)
        files=[p for p in dest.iterdir() if re.fullmatch(r'[0-9]{8}T[0-9]{12}\.aes',p.name)]
        keyfile=home/'key'
        if not keyfile.exists():
            require(action=='init' and not files,'missing key, refusing fresh start')
            atomic(keyfile,secrets.token_bytes(32))
        key=read(keyfile,32)
        require(len(key)==32 and keyfile.stat().st_mode & 0o077==0,'key permissions')
        if files:
            decrypt(key,max(files))
        now=dt.datetime.now(TZ)
        if action=='verify':
            require(files,'no archive')
            path=max(files)
        else:
            plain=pg_dump() if kind=='pg' else etcd_dump()
            require(len(plain)<510*1024*1024,'backup exceeds size guard')
            path=dest/(now.strftime(STAMP)+'.aes')
            check_nas()
            atomic(path,encrypt(key,path.name,plain))
            del plain
            files.append(path)
        payload=decrypt(key,path)
        print(kind,path.name,'NAS authenticated readback',len(payload),'bytes',flush=True)
        if kind=='pg':
            pg_parts(payload)
        else:
            etcd_check(payload,False)
        if action in ('init','verify','test'):
            (pg_restore if kind=='pg' else etcd_restore)(payload)
            atomic(home/'last-restore',path.name.encode(),True)
        if action!='verify':
            atomic(home/'last-backup',path.name.encode(),True)
            for old in set(files)-keep(files,kind,now):
                decrypt(key,old)
                old.unlink()
        print('PASS',kind,action,flush=True)


def cli():
    parser=argparse.ArgumentParser()
    parser.add_argument('kind',choices=['pg','etcd'])
    parser.add_argument('action',choices=['init','backup','test','verify'])
    args=parser.parse_args()
    try:
        cycle(args.kind,args.action)
    except Exception as exc:
        # Do not leak command output, SQL or credentials.
        reason=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
        raise SystemExit('FAILED '+args.kind+' '+reason) from None


def etcd_dump():
    tls=Path('/etc/kubernetes/pki/etcd')
    with tempfile.TemporaryDirectory(dir=ETCD_HOME) as tmp:
        snap=Path(tmp)/'db'
        run([TOOLS/'etcdctl','--endpoints=https://127.0.0.1:2379','--command-timeout=120s',
             '--cacert='+str(tls/'ca.crt'),'--cert='+str(tls/'healthcheck-client.crt'),
             '--key='+str(tls/'healthcheck-client.key'),'snapshot','save',snap])
        return read(snap)


def probe(data, revision, isolate=True):
    if isolate:
        os.unshare(os.CLONE_NEWNET)
        run(['/usr/sbin/ip','link','set','lo','up'])
    endpoint='http://127.0.0.1:32379'
    peer='http://127.0.0.1:32380'
    proc=subprocess.Popen([TOOLS/'etcd','--name=dr-test','--data-dir='+str(data),
        '--listen-client-urls='+endpoint,'--advertise-client-urls='+endpoint,
        '--listen-peer-urls='+peer,'--initial-advertise-peer-urls='+peer,
        '--initial-cluster=dr-test='+peer,'--log-level=error'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        cmd=[TOOLS/'etcdctl','--endpoints='+endpoint,'--dial-timeout=1s','--command-timeout=3s']
        for _ in range(12):
            require(proc.poll() is None,'isolated etcd exited')
            try:
                run(cmd+['endpoint','health'],timeout=6)
                break
            except RuntimeError:
                time.sleep(0.5)
        else:
            raise RuntimeError('isolated etcd not healthy')
        status=json.loads(run(cmd+['endpoint','status','-w','json']))[0]['Status']
        require(status['header']['revision']>=revision,'revision lost')
        for prefix in ('/registry/namespaces/','/registry/pods/','/registry/secrets/'):
            result=json.loads(run(cmd+['get',prefix,'--prefix','--keys-only','--limit=1','-w','json']))
            require(int(result.get('count',0))>0,'expected Kubernetes records missing')
        print('RESTORED etcd isolated endpoint healthy, revision and registry prefixes checked',flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def etcd_check(payload, start):
    with tempfile.TemporaryDirectory(dir=ETCD_HOME) as tmp:
        db=Path(tmp)/'db'
        atomic(db,payload)
        status=json.loads(run([TOOLS/'etcdutl','snapshot','status',db,'-w','json']))
        revision=int(status['revision'])
        require(revision>0 and int(status['totalKey'])>0,'empty etcd snapshot')
        print('etcd revision',revision,'keys',status['totalKey'],flush=True)
        if not start:
            return
        data=Path(tmp)/'restored'
        peer='http://127.0.0.1:32380'
        run([TOOLS/'etcdutl','snapshot','restore',db,'--data-dir='+str(data),'--name=dr-test',
             '--initial-advertise-peer-urls='+peer,'--initial-cluster=dr-test='+peer,
             '--initial-cluster-token=isolated-'+secrets.token_hex(8)])
        pid=os.fork()
        if pid==0:
            try:
                probe(data,revision)
            except BaseException as exc:
                print('Isolated start failed',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__,flush=True)
                os._exit(1)
            os._exit(0)
        require(os.waitpid(pid,0)[1]==0,'isolated restore did not pass')


def etcd_restore(payload):
    etcd_check(payload,True)


if __name__=='__main__':
    cli()
