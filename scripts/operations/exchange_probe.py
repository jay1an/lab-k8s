"""Check two synthetic UIDs on a disposable, explicitly prebound NFS export."""
from contextlib import ExitStack
from pathlib import Path
import runpy
import json
import secrets

trial = runpy.run_path(str(Path(__file__).with_name('home_restore_test.py')))
NS, k, get, check = (trial[key] for key in ('NS','k','get','check'))
TEST = """
import os
uid=os.getuid()
other=64002 if uid==64001 else 64001
p='/test/'+str(uid)
if not os.path.exists(p):
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
        f.write(b'probe')
        os.fsync(f.fileno())
assert open(p,'rb').read()==b'probe'
print('uid',uid,'owner',os.stat(p).st_uid)
q='/test/'+str(other)
if os.path.exists(q):
    for flags in (os.O_RDONLY,os.O_WRONLY):
        try:
            os.close(os.open(q,flags|os.O_NOFOLLOW))
            print('UNSAFE cross access',flags)
        except PermissionError:
            print('denied',flags)
"""


def run():
    import subprocess
    check(subprocess.check_output(['findmnt','-no','SOURCE','/mnt/nas'],text=True).strip()
          =='192.168.1.201:/nas','NAS mount')
    check(get('networkpolicy','isolate-trial')['spec']==dict(podSelector={},policyTypes=['Ingress','Egress']),
          'isolation')
    name='exchange-check-'+secrets.token_hex(8)
    path=Path('/mnt/nas')/name
    with ExitStack() as stack:
        path.mkdir(mode=0o700)
        stack.callback(path.rmdir)
        for uid in (64001,64002):
            stack.callback((path/str(uid)).unlink,missing_ok=True)
        path.chmod(0o777)
        def cleanup(kind,n,uid):
            check(get(kind,n)['metadata']['uid']==uid,'changed object')
            k('delete',kind,n,'--timeout=150s')
        def create(kind,spec,n=name):
            obj=dict(apiVersion='v1',kind=kind,metadata=dict(name=n),spec=spec)
            result=json.loads(k('create','-f','-','-o','json',obj=obj))
            stack.callback(cleanup,kind,n,result['metadata']['uid'])
        common=dict(storageClassName='',accessModes=['ReadWriteMany'])
        create('PersistentVolume',dict(**common,capacity=dict(storage='1Mi'),
               persistentVolumeReclaimPolicy='Retain',claimRef=dict(namespace=NS,name=name),
               mountOptions=['vers=4.1','hard','nosuid','nodev','noexec'],
               nfs=dict(server='192.168.1.201',path='/nas/'+name)))
        create('PersistentVolumeClaim',dict(**common,volumeName=name,resources=dict(requests=dict(storage='1Mi'))))
        passed=True
        for i,uid in enumerate((64001,64002,64001)):
            n=name+'-'+str(i)
            create('Pod',dict(automountServiceAccountToken=False,restartPolicy='Never',
                nodeSelector={'kubernetes.io/hostname':'lab-t4-0'+str(uid-64000)},
                securityContext=dict(runAsUser=uid,runAsGroup=uid,runAsNonRoot=True,
                    seccompProfile={'type':'RuntimeDefault'}),
                containers=[dict(name='check',image=trial['IMAGE'],imagePullPolicy='Never',
                    command=['python3','-IB','-c',TEST],
                    securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                        capabilities={'drop':['ALL']}),
                    volumeMounts=[dict(name='test',mountPath='/test')])],
                volumes=[dict(name='test',persistentVolumeClaim=dict(claimName=name))]),n)
            k('wait','pod/'+n,'--for=jsonpath={.status.phase}=Succeeded','--timeout=75s')
            lines=k('logs',n).splitlines()
            print(lines,flush=True)
            expected=[f'uid {uid} owner {uid}']
            if i:
                expected.extend(['denied 0','denied 1'])
            passed &= lines==expected
    check(passed,'NAS identity isolation failed, do not deploy')


if __name__=='__main__':
    run()
