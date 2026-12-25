"""Publish only the pending R44 pilot volume. Drop temporary RoleBinding on every exit."""
import json
from contextlib import contextmanager
import sys
import time
from pathlib import Path
import yaml
sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_gate import base, contract, create, pilot
from exchange_pilot import path, nc
from exchange_release import root, runtime, k, get, require

a,ns=pilot()
b=json.loads(path.read_text())
sid=b['storage_id']
require(b==dict(storage_id=sid,coder_uuid=a['coder_user_id'],posix_uid=a['posix'],
                nc_uid=nc['mapped'](1,a['idp_user_id']),enabled=True,generation=a.get('exchange_generation', 1)),'binding')
claim='exchange-'+sid
def phase():
    annotations=get('ns',ns)['metadata']['annotations']
    for key,val in [('storage-id',sid),('claim',claim),('generation',str(b['generation'])),('uid',str(a['posix']))]:
        require(annotations['lab.example/exchange-'+key]==val,'runtime drift '+key)
    return annotations['lab.example/exchange-phase']


@contextmanager
def publisher(dav=False):
    roles=list(yaml.safe_load_all((base/'rbac.yaml').read_text().replace(
        'coder-u-00000000-0000-4000-8000-000000000001',ns).replace('11111111111111111111111111111111',sid)))
    role,grant=roles[2:] if dav else roles[:2]
    account=grant['subjects'][0]
    actor='system:serviceaccount:lab-publisher:'+account['name']
    require(account['namespace']=='lab-publisher' and grant['metadata']['namespace']==ns,'wrong publisher')
    create(role)
    name=grant['metadata']['name']
    old=json.loads(k('create','-f','-','-o','json',obj=grant))
    try:
        time.sleep(1)
        yield ['-n',ns,'--as',actor]
    finally:
        require(get('rolebinding',name,'-n',ns)['metadata']['uid']==old['metadata']['uid'],'publisher replaced')
        k('delete','rolebinding',name,'-n',ns)
        print('PASS temporary publisher binding removed')


def volume():
    pvc=get('pvc',claim,'-n',ns)
    uid=pvc['metadata']['uid']
    handle='pvc-'+uid
    require(pvc['status']['phase']=='Bound' and pvc['spec']['volumeName']==handle and
            pvc['metadata']['labels']['lab.example/owner-id']==a['coder_user_id'] and
            pvc['spec']['storageClassName']=='lab-exchange-longhorn','PVC mismatch')
    pv=get('pv',handle)['spec']
    ref=pv['claimRef']
    require((ref['name'],ref['uid'],ref['namespace'])==(claim,uid,ns) and
            pv['csi']['volumeHandle']==handle and pv['csi']['driver']=='driver.longhorn.io' and
            pv['persistentVolumeReclaimPolicy']=='Retain' and pv['accessModes']==['ReadWriteMany'] and
            pv['capacity']['storage']=='10Gi' and pv['storageClassName']=='lab-exchange-longhorn','PV mismatch')
    return uid,handle


def provision():
    require(phase()=='pending','not pending')
    obj=contract['pending_pvc']({'binding':b},True)
    if not k('get','pvc',claim,'-n',ns,'--ignore-not-found','-o','name'):
        with publisher() as actor:
            require(phase()=='pending','phase changed')
            k(*actor,'create','--dry-run=server','-f','-',obj=obj)
            k(*actor,'create','-f','-',obj=obj)
    k('wait','-n',ns,'pvc/'+claim,'--for=jsonpath={.status.phase}=Bound','--timeout=100s')
    uid,handle=volume()
    print('PASS retained RWX 10Gi volume, same UID and handle')


if __name__=='__main__':
    provision()
