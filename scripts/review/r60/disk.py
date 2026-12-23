"""Short-lived RWX timing trial. Only dynamically provisioned blank claims, no user mounts."""
import argparse
from contextlib import contextmanager
import json
import secrets
import subprocess
import time

ctx='kubernetes-admin@lab-gpu-cloud'
ns='lab-r60-'+secrets.token_hex(6)
NODES=('lab-t4-01','lab-t4-02')
PAUSE='registry.k8s.io/pause:3.10.2'
EXPECTED='sha256:4a83b15d3ecfe0d916b2d0a7991bc2854a629b8097017c2ee1ff65b30ae4c07c'
SLEEP='lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76'
label={'lab.example.org/disposable':ns}
clock=time.monotonic



def k(*args, obj=None, timeout=30):
    result=subprocess.run(['kubectl','--context',ctx,*args], input=json.dumps(obj) if obj else None,
                          capture_output=True, text=True,timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr[:380])
    return result.stdout.strip()


def check(test, reason):
    if not test:
        raise RuntimeError(reason)


def created(kind,name,spec=None,api='v1',owner=None,**kw):
    meta=dict(name=name,labels=label)
    if kind not in ('Namespace','StorageClass'):
        meta['namespace']=ns
    if kind=='Namespace':
        meta['labels']={**label,'pod-security.kubernetes.io/enforce':'restricted'}
    if owner:
        meta['ownerReferences']=[dict(apiVersion='v1',kind='Pod',name=owner['name'],uid=owner['uid'])]
    obj=dict(apiVersion=api,kind=kind,metadata=meta,**kw)
    if spec:obj['spec']=spec
    result=json.loads(k('create','-f','-','-o','json',obj=obj))
    return result['metadata']


def get(kind,name,namespace=ns):
    where=['-n',namespace] if namespace else []
    return json.loads(k(*where,'get',kind,name,'-o','json','--ignore-not-found') or '{}')


def remove(kind,meta,namespace=ns,wait=True):
    where=['-n',namespace] if namespace else []
    current=get(kind,meta['name'],namespace)
    if not current: return
    check(current['metadata']['uid']==meta['uid'] and current['metadata']['labels']['lab.example.org/disposable']==ns,'foreign object')
    args=['--timeout=100s'] if wait else ['--wait=false']
    print(k(*where,'delete',kind,meta['name'],'--cascade=background',*args,timeout=115))


def wait_until(fn,timeout=95):
    limit=clock()+timeout
    while clock()<limit:
        result=fn()
        if result:return result
        time.sleep(.75)
    raise TimeoutError(str(fn))


def pod(name,node,parent=None):
    holder=parent is not None
    c=dict(name='pause',image=PAUSE,imagePullPolicy='Never',
           securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,capabilities={'drop':['ALL']}),
           resources={side:{'cpu':'100m','memory':'128Mi','ephemeral-storage':'1Mi'} for side in ('requests','limits')})
    if not holder:c['volumeMounts']=[dict(name='blank',mountPath='/blank',readOnly=holder)]
    if holder:
        c.update(name='grace',image=SLEEP,command=['/usr/bin/sleep','2147483647'],
                 lifecycle=dict(preStop={'sleep':{'seconds':25}}))
    spec=dict(nodeSelector={'lab.example/role':'compute','kubernetes.io/hostname':node},
              enableServiceLinks=False,automountServiceAccountToken=False,restartPolicy='Never',
              terminationGracePeriodSeconds=29 if holder else 2,activeDeadlineSeconds=140,
              securityContext=dict(runAsNonRoot=True,runAsUser=65532,runAsGroup=65532,seccompProfile={'type':'RuntimeDefault'}),
              containers=[c],volumes=[dict(name='blank',persistentVolumeClaim=dict(claimName='blank',readOnly=holder))])
    if holder:
        spec.update(priorityClassName='lab-batch')
    before=clock()
    meta=created('Pod',name,spec,owner=parent)
    def ready():
        p=get('pod',name)
        check(p.get('status',{}).get('phase') not in ['Failed','Succeeded'],'unexpected terminal pod')
        statuses=p.get('status',{}).get('containerStatuses',[])
        check(not any(cs.get('state',{}).get('waiting',{}).get('reason')=='ErrImageNeverPull' for cs in statuses),
              'exact image unavailable')
        if holder:
            check('volumeMounts' not in p['spec']['containers'][0] and 'volumeDevices' not in p['spec']['containers'][0],
                  'helper exposed storage')
        return next((cs for cs in p['status'].get('containerStatuses',[]) if cs['ready']),None)
    cs=wait_until(ready)
    if holder:
        print('helper live spec',json.dumps(get('pod',name)['spec']))
    else:
        check(cs['imageID']==EXPECTED,'unexpected pause image')
    print(name,node,'ready',round(clock()-before,2),'seconds',cs['imageID'])
    return meta


def mark(vol):
    share=get('sharemanager.longhorn.io',vol,'longhorn-system')
    details=get('pod','share-manager-'+vol,'longhorn-system').get('metadata',{})
    va=get('volumeattachment.longhorn.io',vol,'longhorn-system')
    types=sorted(t['type'] for t in (va.get('spec',{}).get('attachmentTickets') or {}).values())
    return share.get('status',{}).get('state'),details.get('uid','')[:10],bool(details.get('deletionTimestamp')),types


@contextmanager
def blank_volume(capacity="128Mi"):
    sc=space=vol=None
    try:
        check(subprocess.check_output(['kubectl','config','current-context'],text=True).strip()==ctx,'wrong context')
        params=get('storageclass','lab-home-longhorn',None)['parameters']
        check(params['numberOfReplicas']=='1' and not params.get('fromBackup'),'expect empty new storage only')
        space=created('Namespace',ns)
        created('NetworkPolicy','deny',dict(podSelector={},policyTypes=['Ingress','Egress']),api='networking.k8s.io/v1')
        sc=created('StorageClass',ns,api='storage.k8s.io/v1',provisioner='driver.longhorn.io',
                   parameters=params,reclaimPolicy='Delete',volumeBindingMode='Immediate')
        claim=created('PersistentVolumeClaim','blank',dict(storageClassName=ns,accessModes=['ReadWriteMany'],
                        resources={'requests':{'storage':capacity}}))
        vol=wait_until(lambda:get('pvc','blank')['spec'].get('volumeName'),35)
        pv=get('pv',vol,None)
        check(pv['spec']['claimRef']['uid']==claim['uid'] and pv['spec']['persistentVolumeReclaimPolicy']=='Delete'
              and pv['spec']['storageClassName']==ns and pv['spec']['csi']['driver']=='driver.longhorn.io','expected ephemeral binding')
        print('new volume',vol)
        yield vol
    finally:
        if space:remove('namespace',space,None)
        if sc:remove('storageclass',sc,None)
        if vol:
            wait_until(lambda:not get('pv',vol,None) and not get('volume.longhorn.io',vol,'longhorn-system'),100)
            print('PASS PV and Longhorn resources gone')


def experiment(node,move):
    target=NODES[1-NODES.index(node)] if move else node
    print('disposable',ns,'compute',node,'to',target,'no mounts inside helper')
    with blank_volume() as vol:
        owner=pod('client',node)
        prior=mark(vol)
        check(prior[0]=='running' and prior[1] and not prior[2],'not running')
        pod('grace',node,owner)
        print('before normal stop',prior)
        remove('pod',owner,wait=False)
        stop=clock()
        wait_until(lambda:get('pod','grace').get('metadata',{}).get('deletionTimestamp'),12)
        stable=True
        previous=None
        while clock()-stop<13:
            sample=mark(vol)
            if sample!=previous:
                print('seconds from stop',round(clock()-stop,2),sample)
            stable &= sample==prior
            previous=sample
            time.sleep(1)
        check(stable,'share interrupted after client stop')
        print('same session, checking immediate new claimant')
        nxt=pod('restart',target)
        check(mark(vol)[:3]==prior[:3],'share session changed on restart')
        wait_until(lambda:not get('pod','grace'),45)
        check(mark(vol)[:3]==prior[:3],'grace ended early')
        remove('pod',nxt,wait=False)
        wait_until(lambda:mark(vol)[0]=='stopped',110)
        print('PASS natural cleanup of the empty test volume, reuse',stable)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--node',choices=NODES,default=NODES[0])
    parser.add_argument('--move',action='store_true')
    args=parser.parse_args()
    experiment(args.node,args.move)
