"""Bind the new read-only archive and verify it without updating the live Pod."""
import json
from pathlib import Path
import runpy
import secrets

plan = runpy.run_path(str(Path(__file__).with_name('paper_v2_plan.py')))
cluster, k, check = (plan[n] for n in ('cluster','k','check'))
claim = plan['claim']


def inspect(name, role):
    def execute(*args):
        return k('exec',name,'-c',role,'--',*args)
    lines = execute('cat','/proc/self/mountinfo').splitlines()
    row, = [line.split() for line in lines if line.split()[4]=='/paper-archive-v2']
    idx = row.index('-')
    source = (row[idx+2].rstrip('/')+'/'+row[3].lstrip('/')).rstrip('/')
    check(row[idx+1]=='nfs4' and 'ro' in row[5].split(',')
          and source=='192.168.1.201:/nas/'+plan['store'], 'archive volume mismatch')
    execute('sh','-ec','test "$(id -u)" = 99; cd /paper-archive-v2; '
            'for d in . receipts failures manifests by-year; do test -r "$d" && test -x "$d" || exit 1; done')
    for src, rel in plan['probe']['runtime']():
        check(execute('sha256sum','/opt/lab-papers/'+rel).split()[0] ==
              plan['hashlib'].sha256(src.read_bytes()).hexdigest(), 'unexpected runtime')
    print('PASS UID 99, NAS v2 archive read-only, receipt and failure paths, runtime hashes')


def bind():
    sts = json.loads(k('get','sts/cloud','-o','json'))
    pv, pvc, config = plan['resources']()
    label = config['metadata']['name']
    changes = plan['patch'](sts,label)
    for obj in (pv,pvc):
        cluster['ensure'](obj['kind'],claim,obj['spec'])
    k('wait','--for=jsonpath={.status.phase}=Bound','pvc/'+claim,'--timeout=40s')
    if not k('get','configmap',label,'--ignore-not-found','-o','name'):
        k('create','-f','-',stdin=json.dumps(config))
    got = json.loads(k('get','configmap',label,'-o','json'))
    check(got.get('immutable') and got.get('data')==config['data'] and not got.get('binaryData'),
          'unexpected runtime config')
    name = 'paper-read-'+secrets.token_hex(5)
    pod = cluster['probe'](name)
    pod['metadata']['labels'] = {'app':'paper-read-probe'}
    spec = pod['spec']
    spec.pop('hostAliases',None)
    spec['volumes'] = [dict(name='scratch',emptyDir=dict(medium='Memory',sizeLimit='64Mi'))]
    spec['containers'] = spec['containers'][:1]
    container = spec['containers'][0]
    container['volumeMounts'] = [dict(name='scratch',mountPath='/tmp')]
    for op in changes[1:]:
        (spec['volumes'] if '/volumes/' in op['path'] else container['volumeMounts']).append(op['value'])
    k('create','-f','-',stdin=json.dumps(pod))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=65s')
        inspect(name,'check')
        print(k('exec',name,'-c','check','--','/usr/bin/python3','-IB',
                '/opt/lab-papers/paper_v2_runtime.py','trial'))
    finally:
        k('delete','pod',name,'--timeout=45s')
    print('PASS isolated probe removed, production template unchanged')


if __name__ == '__main__':
    bind()
