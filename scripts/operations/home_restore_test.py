"""One-off restore of daily backups to disposable, isolated volumes."""
import json
import pathlib
import runpy
import secrets
import subprocess
import time
from contextlib import ExitStack

daily = runpy.run_path(str(pathlib.Path(__file__).with_name('home_daily.py')))
check = daily['check']
NS = 'lab-longhorn-nas-test'
IMAGE = 'lab.local/workspace-cpu@sha256:af8a5a4cc0e6d5d6c258b6483d0d968cc753c3d2e29853760df48ce42bf605b4'
READ = """
import os, stat, hashlib
p='/restore'
assert os.statvfs(p).f_flag & os.ST_RDONLY
dev=os.lstat('/restore/dev')
assert stat.S_ISDIR(dev.st_mode)
uid=dev.st_uid
print(uid,flush=True)
if uid==os.getuid():
    count=size=denied=0
    def fail(e):
        global denied
        if not isinstance(e,PermissionError): raise e
        denied+=1
    for root,dirs,files,fd in os.fwalk(p,onerror=fail):
        if root==p and 'lost+found' in dirs: dirs.remove('lost+found')
        for f in files:
            if not stat.S_ISREG(os.stat(f,dir_fd=fd,follow_symlinks=False).st_mode): continue
            try:
                with os.fdopen(os.open(f,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd),'rb') as src:
                    h=hashlib.sha256()
                    for block in iter(lambda: src.read(1048576),b''): h.update(block)
                    src.seek(0)
                    verify=hashlib.sha256()
                    for block in iter(lambda: src.read(1048576),b''): verify.update(block)
                    assert h.digest()==verify.digest()
                    size+=src.tell()
                    count+=1
            except PermissionError as e:
                fail(e)
    print('read',count,size,denied)
"""


def k(*args, obj=None):
    return subprocess.check_output(['kubectl','-n',NS,*args], text=True,
        input=json.dumps(obj) if obj else None,timeout=190)


def get(kind,name):
    return json.loads(k('get',kind,name,'-o','json'))


def restore(s, *, uid=1000, reader=READ):
    name = 'home-check-'+secrets.token_hex(5)
    print(name,s['volumeName'],flush=True)
    with ExitStack() as stack:
        def cleanup(kind,n,uid):
            check(get(kind,n)['metadata']['uid']==uid,'object replaced')
            k('delete',kind,n,'--timeout=180s')
        def create(kind,spec,n=name):
            m=dict(name=n,labels={'lab.example/trial':name})
            obj=dict(apiVersion='v1',kind=kind,metadata=m,spec=spec)
            if kind=='StorageClass':
                obj=dict(apiVersion='storage.k8s.io/v1',kind=kind,metadata=m,**spec)
            created=json.loads(k('create','-f','-','-o','json',obj=obj))
            stack.callback(cleanup,kind,n,created['metadata']['uid'])
        create('StorageClass',dict(provisioner='driver.longhorn.io',reclaimPolicy='Delete',
            volumeBindingMode='Immediate',parameters=dict(backupTargetName='nas-main',
            numberOfReplicas='1',fsType='ext4',dataLocality='disabled',fromBackup=s['url'])))
        create('PersistentVolumeClaim',dict(storageClassName=name,accessModes=['ReadWriteOnce'],
            resources={'requests':{'storage':s['volumeSize']}}))
        k('wait','pvc/'+name,'--for=jsonpath={.status.phase}=Bound','--timeout=150s')
        pv=get('pv',get('pvc',name)['spec']['volumeName'])['spec']
        handle=pv['csi']['volumeHandle']
        check(pv['storageClassName']==name and handle!=s['volumeName'] and
              daily['get']('volumes.longhorn.io',handle)['spec']['fromBackup']==s['url'],'restore source')
        for i in range(2):
            n=name+'-'+str(i)
            create('Pod',dict(automountServiceAccountToken=False,restartPolicy='Never',
                nodeSelector={'kubernetes.io/hostname':'lab-t4-02'},
                securityContext=dict(runAsUser=uid,runAsGroup=uid,runAsNonRoot=True,
                    seccompProfile={'type':'RuntimeDefault'}),
                containers=[dict(name='check',image=IMAGE,imagePullPolicy='Never',
                    command=['python3','-IB','-c',reader],
                    securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                        capabilities={'drop':['ALL']}),
                    volumeMounts=[dict(name='copy',mountPath='/restore',readOnly=True)])],
                volumes=[dict(name='copy',persistentVolumeClaim=dict(claimName=name,readOnly=True))]),n)
            for _ in range(120):
                phase=get('pod',n)['status']['phase']
                if phase in ('Succeeded','Failed'):
                    break
                time.sleep(3)
            if phase=='Failed':
                print(n, [l.split(':')[0] for l in k('logs',n).splitlines() if 'Error:' in l],flush=True)
            check(phase=='Succeeded','read failure '+phase)
            out=k('logs',n).split()
            print(name,out,flush=True)
            owner=int(out[0])
            if owner==uid and len(out)==5:
                check(out[-1]=='0','unreadable paths')
                print(name,'PASS isolated read',flush=True)
                return
            check(0<owner<65536,'unexpected owner')
            uid=owner
        raise RuntimeError('owner mismatch')


if __name__=='__main__':
    check(get('networkpolicy','isolate-trial')['spec']==dict(podSelector={},policyTypes=['Ingress','Egress']),
          'isolation')
    volumes=daily['homes']()
    backups=daily['latest'](volumes)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(4,len(volumes))) as pool:
        list(pool.map(restore,backups.values()))
    check(len(backups)==len(volumes),'missing daily backups')
