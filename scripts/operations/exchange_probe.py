"""Check two synthetic UIDs on a disposable, explicitly prebound NFS export."""
from contextlib import ExitStack
from pathlib import Path
import runpy
import json
import secrets
import argparse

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


# The dedicated test share is mounted by compute nodes only. No mount on 01.
DEDICATED = """
import os, sys, stat
prefix, action = sys.argv[1:]
uid = os.getuid()
own = '/test/' + prefix + '-' + str(uid)
peer = '/test/' + prefix + '-' + str(128003 - uid)
token = (prefix + '-' + str(uid)).encode()
if action == 'create':
    with os.fdopen(os.open(own, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600),'wb') as f:
        f.write(token)
        os.fsync(f.fileno())
with os.fdopen(os.open(own, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
    meta = os.fstat(f.fileno())
    assert stat.S_ISREG(meta.st_mode) and f.read(len(token)+1) == token
if action == 'cleanup':
    os.unlink(own)
    print('removed',uid)
else:
    print(action,uid,meta.st_uid,meta.st_gid,oct(stat.S_IMODE(meta.st_mode)))
    if action == 'check':
        for mode in (os.O_RDONLY,os.O_WRONLY):
            try:
                os.close(os.open(peer,mode|os.O_NOFOLLOW|os.O_NONBLOCK))
                print('unsafe',mode)
            except PermissionError:
                print('denied',mode)
"""


def run(dedicated=False, dry=False):
    import subprocess
    if not dedicated:
        check(subprocess.check_output(['findmnt','-no','SOURCE','/mnt/nas'],text=True).strip()
          =='192.168.1.201:/nas','NAS mount')
    check(get('networkpolicy','isolate-trial')['spec']==dict(podSelector={},policyTypes=['Ingress','Egress']),
          'isolation')
    name='exchange-check-'+secrets.token_hex(8)
    path=Path('/mnt/nas')/name
    with ExitStack() as stack:
        if not dedicated:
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
            if dry:
                k('create','--dry-run=server','-f','-',obj=obj)
                return
            result=json.loads(k('create','-f','-','-o','json',obj=obj))
            stack.callback(cleanup,kind,n,result['metadata']['uid'])
        common=dict(storageClassName='',accessModes=['ReadWriteMany'])
        create('PersistentVolume',dict(**common,capacity=dict(storage='1Mi'),
               persistentVolumeReclaimPolicy='Retain',claimRef=dict(namespace=NS,name=name),
               mountOptions=['vers=4.1','hard','nosuid','nodev','noexec'],
               nfs=dict(server='192.168.1.201',path='/exchange-test' if dedicated else '/nas/'+name)))
        create('PersistentVolumeClaim',dict(**common,volumeName=name,resources=dict(requests=dict(storage='1Mi'))))
        def probe(uid,node,action):
            n=f'{name}-{action}-{uid}'
            args=[DEDICATED,name,action] if dedicated else [TEST]
            create('Pod',dict(automountServiceAccountToken=False,restartPolicy='Never',
                nodeSelector={'kubernetes.io/hostname':'lab-t4-0'+str(node)},
                securityContext=dict(runAsUser=uid,runAsGroup=uid,runAsNonRoot=True,
                    seccompProfile={'type':'RuntimeDefault'}),
                containers=[dict(name='check',image=trial['IMAGE'],imagePullPolicy='Never',
                    command=['python3','-IB','-c',*args],
                    securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                        capabilities={'drop':['ALL']}),
                    volumeMounts=[dict(name='test',mountPath='/test')])],
                volumes=[dict(name='test',persistentVolumeClaim=dict(claimName=name))]),n)
            if dry:
                return []
            k('wait','pod/'+n,'--for=jsonpath={.status.phase}=Succeeded','--timeout=75s')
            lines=k('logs',n).splitlines()
            print(n,lines,flush=True)
            return lines

        if dedicated:
            passed=True
            with ExitStack() as clean:
                def remove(uid,node):
                    result=probe(uid,node,'cleanup')
                    check(dry or result==[f'removed {uid}'],'incomplete cleanup')
                for action in ('create','check'):
                    for uid in (64001,64002):
                        node=uid-64000
                        if action=='check':
                            node=3-node
                        result=probe(uid,node,action)
                        if action=='create':
                            clean.callback(remove,uid,node)
                        expected=[f'{action} {uid} {uid} {uid} 0o600']
                        if action=='check':
                            expected.extend(['denied 0','denied 1'])
                        passed &= result==expected
            check(dry or passed,'exchange-test UID/GID or isolation failure')
            print('Server validation only, no mounts' if dry else 'PASS two ordinary UIDs across both nodes')
            return

        passed=True
        for i,uid in enumerate((64001,64002,64001)):
            lines=probe(uid,uid-64000,str(i))
            expected=[f'uid {uid} owner {uid}']
            if i:
                expected.extend(['denied 0','denied 1'])
            passed &= lines==expected
    check(passed,'NAS identity isolation failed, do not deploy')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--dedicated',action='store_true',help='only use a new empty /exchange-test export')
    parser.add_argument('--dry-run',action='store_true',help='validate dedicated resources on server without mounting')
    args=parser.parse_args()
    run(args.dedicated or args.dry_run,args.dry_run)
