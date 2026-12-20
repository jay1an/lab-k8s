"""R50 staged release. No student binding, workspace writes or token changes."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


root = Path(__file__).resolve().parents[2]
ops = root / 'scripts/operations'
images = {
    'lab-policy': ('lab-policy', 'lab-control-02', 'ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238',
                   'ae4be608a64804246c62e3c87a231247cc7eba378ab6db7d5b3d38f712890886'),
    'lab-runtime': ('lab-runtime-system', 'lab-control-01', '0f33ddc071ec67e69774c5eb6e1b11e19369c6d12bef2f1394f03086c1d4d391',
                    '8b29c0248e3b460b1884ca30198f45b5e4c693d36fee49b9ee3e106c095ddb01')
}
runtime = dict(PUBLISHER_NAMESPACE='lab-publisher', PUBLISHER_SERVICE_ACCOUNT='exchange',
               DAV_PUBLISHER_NAMESPACE='lab-publisher', DAV_PUBLISHER_SERVICE_ACCOUNT='exchange-dav',
               BOOTSTRAP_IMAGE='lab.local/lab-exchange-bootstrap@sha256:71f4eeb52f9aaeb7e7d223cc4a91df000aeb2089c2aed56d266eb06e2859ee0d',
               DAV_IMAGE='lab.local/lab-exchange-dav@sha256:5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed',
               PROVISIONER_NAMESPACE='longhorn-system', PROVISIONER_SERVICE_ACCOUNT='longhorn-csi-service-account')


def require(ok, why):
    if not ok:
        raise SystemExit(why)


def k(*args, obj=None):
    return subprocess.check_output(['kubectl', *args], text=True, timeout=205,
                                   input=json.dumps(obj) if obj is not None else None).strip()


def get(*args):
    return json.loads(k('get', *args, '-o', 'json'))


def patch(ns, app, changes, dry=False):
    args = ['patch', 'deployment', app, '-n', ns, '--type=json', '--patch-file=/dev/stdin']
    if dry:
        args.append('--dry-run=server')
    print(k(*args, obj=changes))


def release(app, apply):
    ns, node, old, new = images[app]
    ref = 'localhost/'+app+'@sha256:'
    deploy = get('deploy', app, '-n', ns)
    spec = deploy['spec']['template']['spec']
    c, = spec['containers']
    require(c['name'] == app and c['imagePullPolicy']=='Never' and
            spec['nodeSelector']['kubernetes.io/hostname']==node and
            deploy['status'].get('readyReplicas')==deploy['spec']['replicas']==1, 'deployment drift')
    if apply:
        for _ in range(45):
            if any(ref+new in i['names'] for i in get('node', node)['status']['images']):
                break
            time.sleep(2)
        else:
            raise SystemExit('node cache has not reported the pinned image')
    env = {'LAB_EXCHANGE_'+a:b for a,b in runtime.items()} if app=='lab-runtime' else {'LAB_POLICY_EXCHANGE_ENABLED':'true'}
    present = {a['name']:a.get('value') for a in c.get('env',[]) if 'EXCHANGE' in a['name']}
    if c['image']==ref+new:
        require(env==present, 'unexpected exchange settings')
        print('PASS already updated',app)
        return
    required = env if app=='lab-runtime' else {}
    require(c['image']==ref+old and present==required, 'unknown image or settings')
    path = '/spec/template/spec/containers/0/'
    changes = [dict(op='test',path='/metadata/resourceVersion',value=deploy['metadata']['resourceVersion']),
               dict(op='replace',path=path+'image',value=ref+new),
               dict(op='add',path=path+'env',value=c.get('env',[])+[dict(name=a,value=b) for a,b in env.items() if a not in present])]
    patch(ns,app,changes,True)
    if not apply:
        return
    patch(ns,app,changes)
    try:
        print(k('rollout','status','-n',ns,'deployment/'+app,'--timeout=150s'))
        fresh=get('deploy',app,'-n',ns)
        require(fresh['spec']['template']['spec']['containers'][0]['image']==ref+new,'rollout changed')
    except (subprocess.SubprocessError, KeyboardInterrupt):
        current=get('deploy',app,'-n',ns)
        if current['metadata']['generation']==deploy['metadata']['generation']+1:
            patch(ns,app,[dict(op='test',path=path+'image',value=ref+new),
                          dict(op='test',path=path+'env',value=changes[-1]['value']),
                          dict(op='replace',path=path+'image',value=ref+old),
                          dict(op='replace',path=path+'env',value=c.get('env',[]))])
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--runtime-only',action='store_true')
    args=parser.parse_args()
    targets=['lab-runtime'] if args.runtime_only else list(images)
    subprocess.run([sys.executable,'-IB',ops/'platform-backup/check.py'],check=True)
    require(get('deploy','csi-provisioner','-n','longhorn-system')['spec']['template']['spec']['serviceAccountName']==runtime['PROVISIONER_SERVICE_ACCOUNT'],'CSI')
    for app in targets:
        release(app,False)
    if args.apply:
        for app in targets:
            release(app,True)
