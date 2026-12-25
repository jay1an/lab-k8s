"""Initialize the pending retained volume, collect actual attach-time health, verify before ready."""
import json
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_volume import phase,volume,ns,b,sid,a,claim,publisher,runtime,path,root,k,get,require
sys.path.insert(0,str(root/'deploy/platform'))
from exchange_longhorn import contract,verify,bootstrap

def health(handle):
    lh=['-n','longhorn-system']
    v=get('volumes.longhorn.io',handle,*lh)
    if v['status']['robustness']!='healthy':
        return None
    reps=[dict(node=r['spec']['nodeID'],healthy=r['status']['currentState']=='running')
          for r in get('replicas.longhorn.io',*lh)['items'] if r['spec']['volumeName']==handle]
    sm=next((p for p in get('pods',*lh)['items'] if p['metadata']['name']=='share-manager-'+handle),None)
    if not sm or not any(x['type']=='Ready' and x['status']=='True' for x in sm['status']['conditions']):
        return None
    return dict(volume=dict(name=v['metadata']['name'],robustness=v['status']['robustness'],replicas=reps),
                shareManager=dict(ready=True,node=sm['spec']['nodeName']))


def run(args=None):
    args=sys.argv[1:] if args is None else args
    require(phase()=='pending','not pending')
    uid,handle=volume()
    directory=path.parent
    anchor=directory/'volume.json'
    expected=dict(binding=b,namespace=ns,claim=claim,pvc_uid=uid,volume_handle=handle)
    if not anchor.exists():
        with anchor.open('x') as f:
            json.dump(expected,f)
    require(json.loads(anchor.read_text())==expected,'changed volume')
    row=dict(binding=b,namespace=ns,pending=dict(exchange=dict(storage_id=sid,claim=claim,posix_uid=b['posix_uid'],
        capacity_bytes=contract.CAPACITY,generation=b['generation'],phase='pending',pvc_uid='',volume_handle='')))
    candidate=contract.candidate([row],True)
    fixture=(root/'deploy/platform/exchange_longhorn/tests/bootstrap-pod.example.json').read_text()
    render=fixture.replace('1'*32,sid).replace('00000000-0000-4000-8000-000000000001',b['coder_uuid'])
    render=render.replace('31011',str(b['posix_uid'])).replace('00000000-0000-0000-0000-000000000065',uid)
    pod=json.loads(render)['pod']
    pod['spec']['containers'][0]['image']=runtime['BOOTSTRAP_IMAGE']
    pod['metadata']['labels']['lab.example/generation'] = str(b['generation'])
    pod['spec']['containers'][0]['args'][-1] = str(b['generation'])
    bootstrap.validate_pod_plan(dict(pod=pod))
    name='exchange-bootstrap-'+sid
    require(pod['metadata']['name']==name and pod['metadata']['namespace']==ns,'pod identity')
    pvc=get('pvc',claim,'-n',ns)
    pv=get('pv',handle)['spec']
    sc=get('sc',contract.CLASS)
    obs=dict(observed=True,source='cluster',namespace=ns,claim=claim,pvc_uid=uid,volume_handle=handle,
             pvc=dict(uid=pvc['metadata']['uid'],phase=pvc['status']['phase'],accessModes=pvc['spec']['accessModes'],
                      capacity=pvc['status']['capacity']['storage'],storageClassName=pvc['spec']['storageClassName']),
             pv=dict(pv,reclaimPolicy=pv['persistentVolumeReclaimPolicy']),
             storageClass=dict(name=sc['metadata']['name'],parameters=sc['parameters']))
    if args == ['--check-minimum']:
        limits=get('limitrange','-n',ns)['items']
        rule,=[r for lim in limits for r in lim['spec']['limits'] if r['type']=='Container']
        res=pod['spec']['containers'][0]['resources']['requests']
        require(all(res[key]==rule['min'][key] for key in ('cpu','memory')),'bootstrap request drift')
        print('Checking namespace minimum',res)
        with publisher() as actor:
            k(*actor,'create','--dry-run=server','-f','-',obj=pod)
        print('PASS minimum dry-run only')
        return
    require(not args,'unknown arguments')
    with publisher() as actor:
        require(phase()=='pending' and volume()==(uid,handle),'state changed')
        k(*actor,'create','--dry-run=server','-f','-',obj=pod)
        live=json.loads(k(*actor,'create','-f','-','-o','json',obj=pod))
        try:
            status=None
            for _ in range(90):
                status=status or health(handle)
                current=get('pod',name,'-n',ns)
                state=current['status']['phase']
                if state in ('Succeeded','Failed'):
                    break
                time.sleep(1)
            require(state=='Succeeded' and current['metadata']['uid']==live['metadata']['uid'],'init '+state)
            require(status,'no healthy attach observation')
            obs.update(status)
            obs['bootstrap']=json.loads(k('logs',name,'-n',ns))
            require(bootstrap.pod_plan(row,candidate,obs,runtime['BOOTSTRAP_IMAGE'])['pod']==pod,'plan mismatch')
            ready=verify.ready_from_observation(candidate,obs,sid)
            result=verify.verify(candidate,ready,obs)
            require(result['publishable'],result['problems'])
            require(volume()==(uid,handle) and phase()=='pending','binding changed')
            (directory/'verified.json').write_text(json.dumps(result))
            print('PASS real two-node replicas and share manager, bootstrap and volume')
        finally:
            require(get('pod',name,'-n',ns)['metadata']['uid']==live['metadata']['uid'],'bootstrap replaced')
            k(*actor,'delete','pod',name,'--timeout=90s')


if __name__=='__main__':
    run()
