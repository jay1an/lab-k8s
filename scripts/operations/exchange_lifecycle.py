"""Coordinator-only live trial. Uses a NEW restricted namespace and disposable volume."""
import copy
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess as sp
import sys
import tempfile
import time
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exchange_trial import ROOT, IMAGE, check, contract, lh, nodes
sys.path.insert(0, str(ROOT/'deploy/platform'))
from exchange_longhorn import execution

BASE = ROOT/'deploy/platform/exchange_longhorn'
NS = 'r50-check-'+secrets.token_hex(6)
SA = 'system:serviceaccount:'+NS+':exchange'
TRIAL = {'lab.example/trial':NS}
ROW = json.loads((BASE/'tests/fixtures.json').read_text())[0]
BINDING = ROW['binding']
BOOT = json.loads((BASE/'tests/bootstrap-pod.example.json').read_text())['pod']


def cmd(*args, actor=False, data=None):
    return sp.check_output(['kubectl','-n',NS]+(['--as',SA] if actor else [])+list(args),
                           input=data,timeout=220)


def create(obj, actor=False):
    return json.loads(cmd('create','-f','-','-o','json',actor=actor,data=json.dumps(obj).encode()))


def get(kind,name):
    return json.loads(cmd('get',kind,name,'-o','json'))


def remove(kind,name,uid,actor=False):
    check(get(kind,name)['metadata']['uid']==uid,'replaced object')
    cmd('delete',kind,name,'--timeout=180s',actor=actor)


def can(verb,resource,expected,account=SA):
    result=sp.run(['kubectl','-n',NS,'--as',account,'auth','can-i',verb,resource],
                  capture_output=True,timeout=20)
    check((result.returncode,result.stdout.strip())==((0,b'yes') if expected else (1,b'no')),
          'unexpected access '+verb+' '+resource)


def permissions(path=None):
    create(dict(apiVersion='networking.k8s.io/v1',kind='NetworkPolicy',metadata=dict(name='deny'),
                spec=dict(podSelector={},policyTypes=['Ingress','Egress'])))
    create(dict(apiVersion='v1',kind='ServiceAccount',metadata=dict(name='exchange'),automountServiceAccountToken=False))
    path=path or ROOT/'deploy/lab-runtime/r50-exchange-pilot/rbac.yaml'
    docs=list(yaml.safe_load_all(path.read_text()))
    check(len(docs) in (2,4),'publisher manifests')
    bindings={}
    for index,account in enumerate(['exchange','exchange-dav'][:len(docs)//2]):
        role,rb=docs[2*index:2*index+2]
        check(role['kind']=='Role' and rb['kind']=='RoleBinding' and
              rb['roleRef']['kind']=='Role' and rb['roleRef']['name']==role['metadata']['name'],'local role')
        check(rb['subjects']==[dict(kind='ServiceAccount',name=account,namespace='lab-publisher')],'publisher identity')
        if index:
            create(dict(apiVersion='v1',kind='ServiceAccount',metadata=dict(name=account),automountServiceAccountToken=False))
        rb['subjects'][0]['namespace']=NS
        for obj in [role,rb]:
            obj['metadata']['namespace']=NS
            create(obj)
        bindings[account]=rb['metadata']['name']
    time.sleep(1)
    for verb,res,want in [('create','persistentvolumeclaims',True),('delete','persistentvolumeclaims',False),
                          ('delete','pods/'+BOOT['metadata']['name'],True),('delete','pods/workspace',False),
                          ('create','deployments.apps',False),('get','secrets',False),('create','persistentvolumes',False)]:
        can(verb,res,want)
    print('PASS bootstrap access; no workspace delete, claim delete, DAV deploy, Secret read or PV create')
    if 'exchange-dav' in bindings:
        dav=SA+'-dav'
        name='deployments.apps/exchange-dav-'+BINDING['storage_id']
        for verb,res,want in [('create','deployments.apps',True),('patch',name,True),('delete',name,True),
                              ('patch','deployments.apps/workspace',False),('delete','deployments.apps/workspace',False),
                              ('create','pods',False),('create','persistentvolumeclaims',False),('get','secrets',False),
                              ('delete','persistentvolumeclaims',False),('create','persistentvolumes',False)]:
            can(verb,res,want,dav)
        print('PASS DAV role: named changes only, no Pod, Secret read, PV or PVC grants tested above')
        rb=bindings['exchange-dav']
        remove('rolebinding',rb,get('rolebinding',rb)['metadata']['uid'])
        time.sleep(1)
        can('create','deployments.apps',False,dav)
        print('PASS DAV deployment create revoked')
    return bindings['exchange']


def provision():
    obj=contract['pending_pvc'](ROW,True)
    obj['metadata']['namespace']=NS
    obj['spec']['storageClassName']=NS
    claim=create(obj,True)['metadata']
    name=claim['name']
    cmd('wait','pvc/'+name,'--for=jsonpath={.status.phase}=Bound','--timeout=150s')
    pvname=get('pvc',name)['spec']['volumeName']
    spec=get('pv',pvname)['spec']
    ref=spec['claimRef']
    check((ref['uid'],ref['namespace'],ref['name'])==(claim['uid'],NS,name)
          and spec['storageClassName']==NS and spec['csi']['driver']=='driver.longhorn.io'
          and spec['capacity']['storage']=='10Gi' and spec['accessModes']==['ReadWriteMany']
          and pvname==spec['csi']['volumeHandle']=='pvc-'+claim['uid'],'dynamic binding')
    print('PASS dynamic volume ID equals pvc-<claim UID>, claimRef UID matches',pvname)
    return claim,pvname


def bootstrap(claim,pvname):
    files={p:(BASE/p).read_text() for p in ['contract.py','verify.py','bootstrap.py','bootstrap_entry.py']}
    create(dict(apiVersion='v1',kind='ConfigMap',metadata=dict(name='entry'),immutable=True,data=files))
    pod=copy.deepcopy(BOOT)
    pod['metadata']['namespace']=NS
    spec=pod['spec']
    c=spec['containers'][0]
    c['args'][5:7]=[claim['uid'],pvname]
    c.update(image=IMAGE,command=['python3','-IB','/entry/bootstrap_entry.py'])
    spec['volumes'].append(dict(name='entry',configMap=dict(name='entry')))
    c['volumeMounts'].append(dict(name='entry',mountPath='/entry',readOnly=True))
    spec['activeDeadlineSeconds']=200
    result=create(pod,True)['metadata']
    name=result['name']
    cmd('wait','pod/'+name,'--for=jsonpath={.status.phase}=Succeeded','--timeout=210s')
    evidence=json.loads(cmd('logs',name))
    check(evidence['verified'] and evidence['pvc_uid']==claim['uid'] and evidence['volume_handle']==pvname
          and evidence['files']['mode']=='0700' and evidence['files']['uid']==BINDING['posix_uid'],'bootstrap evidence')
    remove('pod',name,result['uid'],True)
    print('PASS bootstrap entry non-root and named cleanup')


def mount(claim,node,name,readonly=False):
    spec=copy.deepcopy(BOOT['spec'])
    spec['nodeSelector']['kubernetes.io/hostname']=node
    spec.update(activeDeadlineSeconds=300,terminationGracePeriodSeconds=1)
    c=spec['containers'][0]
    c.pop('args')
    c.update(name='check',image=IMAGE,command=['python3','-IB','-c','import time;time.sleep(280)'])
    c['volumeMounts'][0].update(subPath='files',mountPath='/exchange',readOnly=readonly)
    vol=spec['volumes'][0]['persistentVolumeClaim']
    check(vol['claimName']==claim['name'],'unrelated claim')
    vol['readOnly']=readonly
    pod=create(dict(apiVersion='v1',kind='Pod',metadata=dict(name=name),spec=spec))
    cmd('wait','pod/'+name,'--for=condition=Ready','--timeout=190s')
    check(get('pod',name)['spec']['nodeName']==node,'node mismatch')
    return pod['metadata']['uid']


def remote(pod,code,data=b''):
    return cmd('exec','-i',pod,'--','python3','-IB','-c',code,data=data)


def backup(src,key,nas,work):
    evidence=dict(BINDING,verified=True,collector='coordinator',state='stopped')
    (work/'binding').write_text(json.dumps(BINDING))
    (work/'state').write_text(json.dumps(evidence))
    env={'LAB_EXCHANGE_'+k:str(v) for k,v in dict(BACKUP_ENABLED='true',BINDING=work/'binding',
        VOLUME_ROOT=src,BACKUP_ROOT=nas,KEY_FILE=key,STATE_FILE=work/'state').items()}
    result=json.loads(sp.check_output([sys.executable,'-IB',str(BASE/'schedule/backup_entry.py')],env=env,timeout=50))
    check(result['verified'] and result['files']==1,'scheduled backup')
    return result['snapshot']


def exercise(claim,pvname,rb):
    check(sp.check_output(['findmnt','-no','SOURCE','/mnt/nas']).strip()==b'192.168.1.201:/nas','NAS target')
    with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp, tempfile.TemporaryDirectory(dir='/mnt/nas',prefix='r50-encrypted-') as nas:
        work=Path(tmp)
        key=work/'key'
        with key.open('xb') as f:
            os.fchmod(f.fileno(),0o600)
            f.write(os.urandom(32))
        src=work/'volume'
        (src/'files').mkdir(parents=True)
        snaps={}
        previous=None
        for i in range(2):
            writer=mount(claim,nodes[i],'writer')
            if previous is not None:
                check(remote('writer',"import sys;sys.stdout.buffer.write(open('/exchange/probe','rb').read())")==previous,'persistence')
            data=os.urandom(1048579+i)
            remote('writer',"import sys,os;f=open('/exchange/probe','wb');f.write(sys.stdin.buffer.read());f.flush();os.fsync(f.fileno());f.close()",data)
            reader=mount(claim,nodes[1-i],'reader',True)
            reps=[a for a in lh('replicas.longhorn.io')['items'] if a['spec']['volumeName']==pvname]
            check(lh('volumes.longhorn.io',pvname)['status']['robustness']=='healthy' and
                  sorted(a['spec']['nodeID'] for a in reps if a['status']['currentState']=='running')==nodes,'replicas')
            remove('pod','writer',writer)
            only=json.loads(cmd('get','pods','-o','json'))['items']
            check(len(only)==1 and only[0]['metadata']['uid']==reader,'writers present')
            observed=remote('reader',"import os,sys;assert os.statvfs('/exchange').f_flag & os.ST_RDONLY;sys.stdout.buffer.write(open('/exchange/probe','rb').read())")
            check(observed==data,'cross-node bytes')
            (src/'files/probe').write_bytes(observed)
            snap=backup(src,key,nas,work)
            check(snap not in snaps,'overwritten snapshot')
            snaps[snap]=hashlib.sha256(data).digest()
            previous=data
            remove('pod','reader',reader)
            print('PASS writer stopped, other node read-only, encrypted backup',i+1)
        remove('rolebinding',rb,get('rolebinding',rb)['metadata']['uid'])
        time.sleep(2)
        can('create','pods',False)
        can('create','persistentvolumeclaims',False)
        check(get('pvc',claim['name'])['metadata']['uid']==claim['uid'],'claim changed after revocation')
        print('PASS publisher revoked, same claim retained')
        for snap,digest in snaps.items():
            dest=work/snap
            execution.restore_isolated(BINDING,snap,nas,key,dest,src)
            check(hashlib.sha256((dest/'probe').read_bytes()).digest()==digest,'version mismatch')
        print('PASS both historical versions independently restored')


def run(rbac=None):
    print('Disposable trial',NS)
    namespace=create(dict(apiVersion='v1',kind='Namespace',metadata=dict(name=NS,labels={
        **TRIAL,'pod-security.kubernetes.io/enforce':'restricted'})))
    sc=None
    try:
        rb=permissions(rbac)
        if rbac:
            remove('rolebinding',rb,get('rolebinding',rb)['metadata']['uid'])
            time.sleep(1)
            can('create','pods',False)
            can('create','persistentvolumeclaims',False)
            print('PASS bootstrap creation revoked')
            return
        obj=contract['storage_class']()
        obj['metadata']=dict(name=NS,labels=TRIAL)
        obj['reclaimPolicy']='Delete'
        sc=create(obj)
        claim,pvname=provision()
        bootstrap(claim,pvname)
        exercise(claim,pvname,rb)
    finally:
        try:
            remove('namespace',NS,namespace['metadata']['uid'])
        finally:
            if sc:
                remove('storageclass',NS,sc['metadata']['uid'])
    print('Trial namespace and storage class released')


if __name__=='__main__':
    if sys.argv[1:]==['--rbac-only']:
        path=ROOT/'deploy/lab-runtime/r50-exchange-pilot/rbac.yaml'
        check(len(list(yaml.safe_load_all(path.read_text())))==4,'requires two role pairs')
        run(path)
    elif len(sys.argv)==1:
        run()
    else:
        raise SystemExit('expected --rbac-only or no arguments')
