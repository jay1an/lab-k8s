"""Server dry run only. Attach the v2 archive read-only to the app container alone."""
import hashlib
import json
from pathlib import Path
import runpy

probe = runpy.run_path(str(Path(__file__).with_name('paper_v2_probe.py')))
cluster = probe['cluster']
k = cluster['k']
check = cluster['check']
claim = 'lab-cloud-paper-v2-02'
store = 'research-archive/manifests/lab-papers-v2'


def resources():
    _, pv, pvc = cluster['volume']('archive')
    pv['local']['path'] = str(cluster['rt']['base']/store)
    pv['claimRef']['name'] = pvc['volumeName'] = claim
    for kind, spec in [('PersistentVolume',pv),('PersistentVolumeClaim',pvc)]:
        yield dict(apiVersion='v1',kind=kind,metadata=dict(name=claim,labels=cluster['owner']),spec=spec)
    data = {path.replace('/','_'):src.read_text() for src,path in probe['runtime']()}
    digest = hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()[:16]
    yield dict(apiVersion='v1',kind='ConfigMap',immutable=True,data=data,
               metadata=dict(name='paper-v2-'+digest,labels=cluster['owner']))


def patch(sts, config):
    check(sts['metadata']['labels']==cluster['owner'] and sts['spec']['replicas']==1
          and sts['status'].get('readyReplicas')==1 and sts['spec']['updateStrategy']['type']=='OnDelete',
          'unexpected statefulset')
    spec = sts['spec']['template']['spec']
    idx, = [i for i,role in enumerate(spec['containers']) if role['name']=='app']
    check(spec['containers'][idx]['image']==cluster['images']['app'] and
          spec['nodeSelector']['kubernetes.io/hostname']==cluster['node'], 'unexpected target')
    items = [dict(key=path.replace('/','_'),path=path) for _,path in probe['runtime']()]
    changes = [dict(op='test',path='/metadata/resourceVersion',value=sts['metadata']['resourceVersion'])]
    for name, dest, source in [
            ('papers-v2','/paper-archive-v2',dict(persistentVolumeClaim=dict(claimName=claim,readOnly=True))),
            ('papers-code','/opt/lab-papers',dict(configMap=dict(name=config,items=items)))]:
        check(not any(v['name']==name for v in spec['volumes']), 'volume already present')
        changes.append(dict(op='add',path='/spec/template/spec/volumes/-',value=dict(name=name,**source)))
        changes.append(dict(op='add',path=f'/spec/template/spec/containers/{idx}/volumeMounts/-',
                            value=dict(name=name,mountPath=dest,readOnly=True)))
    return changes


if __name__ == '__main__':
    for obj in resources():
        print(k('create','--dry-run=server','-o','name','-f','-',stdin=json.dumps(obj)))
    plan = patch(json.loads(k('get','sts/cloud','-o','json')),obj['metadata']['name'])
    print(k('patch','sts/cloud','--type=json','--dry-run=server','-o','name','-p',json.dumps(plan)))
    print('PASS server dry run only. No volume, config or workload changes.')
