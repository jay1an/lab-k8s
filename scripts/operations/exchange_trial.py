"""Short-lived two-node synthetic storage trial, never uses production claims."""
import json
import runpy
import secrets
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
helpers = runpy.run_path(str(Path(__file__).with_name('home_restore_test.py')))
NS, IMAGE, k, get, check = (helpers[i] for i in ('NS','IMAGE','k','get','check'))
lh = helpers['daily']['get']
contract = runpy.run_path(str(ROOT/'deploy/platform/exchange_longhorn/contract.py'))
nodes = ['lab-t4-01','lab-t4-02']


def run(state, exercise=None):
    check(NS=='lab-longhorn-nas-test' and get('networkpolicy','isolate-trial')['spec']
          ==dict(podSelector={},policyTypes=['Ingress','Egress']), 'isolation')
    if exercise is None:
        check(not state.exists() and not state.with_suffix('.done').exists(), 'use fresh state')
    tag='ex50-'+secrets.token_hex(5)
    print('Trial',tag,flush=True)
    with ExitStack() as stack:
        def cleanup(kind,name,uid):
            check(get(kind,name)['metadata']['uid']==uid,'object replaced')
            k('delete',kind,name,'--timeout=160s')
        def create(obj):
            meta=obj['metadata']
            meta['labels']={'lab.example/trial':tag}
            check(meta['name'].startswith(tag),'unowned')
            out=json.loads(k('create','-f','-','-o','json',obj=obj))
            stack.callback(cleanup,obj['kind'],meta['name'],out['metadata']['uid'])
        sc=contract['storage_class']()
        sc['metadata']['name']=tag
        # Only synthetic test volumes use Delete for automatic cleanup.
        sc['reclaimPolicy']='Delete'
        create(sc)
        records=[]
        for i in range(2):
            name=tag+'-'+str(i)
            uid=31011+i
            create(dict(apiVersion='v1',kind='PersistentVolumeClaim',metadata=dict(name=name),
                        spec=dict(accessModes=['ReadWriteMany'],storageClassName=tag,
                                  resources={'requests':{'storage':'10Gi'}})))
            records.append(dict(name=name,uid=uid))
        for i,r in enumerate(records):
            name,uid=r['name'],r['uid']
            k('wait','pvc/'+name,'--for=jsonpath={.status.phase}=Bound','--timeout=100s')
            claim=get('pvc',name)
            pv=get('pv',claim['spec']['volumeName'])['spec']
            check(pv['claimRef']['uid']==claim['metadata']['uid'] and pv['storageClassName']==tag
                  and pv['csi']['driver']=='driver.longhorn.io','binding')
            r['handle']=pv['csi']['volumeHandle']
            for role,node,path in [('ws',nodes[i],'/exchange'),('dav',nodes[1-i],'/data')]:
                spec=dict(automountServiceAccountToken=False,restartPolicy='Never',activeDeadlineSeconds=1500,
                    terminationGracePeriodSeconds=2,nodeSelector={'kubernetes.io/hostname':node},
                    securityContext=dict(runAsNonRoot=True,runAsUser=uid,runAsGroup=uid,fsGroup=uid,
                        seccompProfile={'type':'RuntimeDefault'}),
                    containers=[dict(name='trial',image=IMAGE,imagePullPolicy='Never',
                        command=['python3','-IB','-c','import time;time.sleep(1450)'],
                        securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                            capabilities={'drop':['ALL']}),
                        volumeMounts=[dict(name='exchange',mountPath=path),dict(name='tmp',mountPath='/tmp')])],
                    volumes=[dict(name='exchange',persistentVolumeClaim=dict(claimName=name)),
                             dict(name='tmp',emptyDir=dict(medium='Memory',sizeLimit='80Mi'))])
                create(dict(apiVersion='v1',kind='Pod',metadata=dict(name=name+'-'+role),spec=spec))
        for r in records:
            for role in ('ws','dav'):
                k('wait','pod/'+r['name']+'-'+role,'--for=condition=Ready','--timeout=160s')
            handle=r['handle']
            vol=lh('volumes.longhorn.io',handle)
            reps=[a for a in lh('replicas.longhorn.io')['items'] if a['spec']['volumeName']==handle]
            check(vol['status']['robustness']=='healthy' and len(reps)==2 and
                  sorted(a['spec']['nodeID'] for a in reps if a['status']['currentState']=='running')==nodes,'replicas')
            print('PASS',handle,vol['spec']['size'],nodes,flush=True)
        check(records[0]['handle']!=records[1]['handle'],'distinct volumes')
        if exercise is not None:
            exercise(records)
        else:
            state.write_text(json.dumps(records))
            for _ in range(1100):
                if state.with_suffix('.done').exists():
                    break
                time.sleep(1)
            state.unlink()
    print('Trial resources released',flush=True)


if __name__=='__main__':
    run(Path(sys.argv[1]))
