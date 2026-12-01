#!/usr/bin/env python3
"""Prepare the reviewed three-owner observer inputs; --execute creates only its read-only identity."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'deploy/coder-candidate/home-pilot-r22/operator'))
from common import BUNDLE, browser_for, old_admin, kubeops, private_write, secret
from render_targets import render

LABEL = 'lab-storage-observer-r30'
NAMESPACE = 'lab-storage-system'
TOKEN_NAME = 'lab-storage-observer-host-token'


def run_kube(args, *, data=None, env=None):
    p = subprocess.run(['kubectl', '--request-timeout=12s', *args], input=data,
                       env=env or kubeops.ENV, capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise ValueError('observer Kubernetes operation failed; credential output omitted')
    return p.stdout


def objects():
    label = {'app.kubernetes.io/managed-by': LABEL}
    return [
        {'apiVersion':'v1','kind':'ServiceAccount','metadata':{'name':'lab-storage-observer','namespace':NAMESPACE,'labels':label}},
        {'apiVersion':'rbac.authorization.k8s.io/v1','kind':'ClusterRole','metadata':{'name':'lab-storage-observer-read','labels':label},
         'rules':[{'apiGroups':[''],'resources':['persistentvolumeclaims','persistentvolumes'],'verbs':['get','list']},
                  {'apiGroups':['longhorn.io'],'resources':['volumes','nodes','replicas'],'verbs':['get','list']}]},
        {'apiVersion':'rbac.authorization.k8s.io/v1','kind':'ClusterRoleBinding','metadata':{'name':'lab-storage-observer-read','labels':label},
         'roleRef':{'apiGroup':'rbac.authorization.k8s.io','kind':'ClusterRole','name':'lab-storage-observer-read'},
         'subjects':[{'kind':'ServiceAccount','name':'lab-storage-observer','namespace':NAMESPACE}]},
        {'apiVersion':'v1','kind':'Secret','type':'kubernetes.io/service-account-token',
         'metadata':{'name':TOKEN_NAME,'namespace':NAMESPACE,'labels':label,
                     'annotations':{'kubernetes.io/service-account.name':'lab-storage-observer'}}},
    ]


def targets():
    accounts = json.loads((BUNDLE/'private/accounts.json').read_text())['accounts']
    admin = old_admin()
    owners = [admin['coder_user_id']] + [next(x['coder_user_id'] for x in accounts if x['username']==name)
                                          for name in ('r22a','r22b')]
    homes = []
    with browser_for(admin, admin=True) as client:
        for owner in owners:
            h = client.api('GET','/api/v2/lab/platform/admin/users/'+owner)['home']
            if h['coder_user_id'] != owner or h['status'] != 'READY':
                raise ValueError('a reviewed owner no longer has a ready Home')
            backend = h.get('backend') or {}
            volume = backend.get('volume_name')
            if not volume:
                raise ValueError('Home has no registered volume')
            pv = kubeops.get('pv', volume, 'default')
            ref = pv['spec'].get('claimRef') or {}
            ns, claim = 'coder-u-'+owner, 'home-'+owner.replace('-','')
            if (ref.get('namespace'),ref.get('name')) != (ns,claim):
                raise ValueError('PV ownership does not match the reviewed Home')
            pvc = kubeops.get('pvc', claim, ns)
            if pvc['spec'].get('volumeName') != volume or pvc['metadata']['uid'] != ref.get('uid'):
                raise ValueError('current PVC/PV binding changed')
            driver = pv['spec'].get('csi',{}).get('driver')
            kind = {'driver.longhorn.io':'longhorn','nfs.csi.k8s.io':'nfs'}.get(driver)
            if not kind or (backend.get('kind') and backend['kind'] != kind):
                raise ValueError('registered backend and PV CSI driver disagree')
            row = {'owner_id':owner,'backend_kind':kind,'volume':volume,'namespace':ns,'claim':claim,
                   'hard_limit_bytes':h['quota']['hard_limit_bytes']}
            if kind == 'nfs':
                attrs = pv['spec']['csi'].get('volumeAttributes',{})
                expected = '/data/lab-storage-platform/users/'+owner.replace('-','')+'/home'
                if attrs.get('share') != expected or h['quota'].get('enforce') != 'project_quota':
                    raise ValueError('legacy Home is outside the reviewed control-node backend')
                row['project_id'] = backend.get('project_id')
            homes.append(row)
    return {'source':'policy+current-pv','homes':homes}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    args = p.parse_args()
    bundle = args.bundle.resolve(strict=True)
    private = bundle/'private/observer-input'
    private.mkdir(mode=0o700,parents=True,exist_ok=True)
    current = targets()
    nfs, lh = render(current)
    if len(nfs) != 1 or len(lh) != 2:
        raise ValueError('reviewed pilot backend set changed; refresh the plan')
    private_write(bundle/'private/homes.json',current)
    for name, users in [('registry-nfs.json',nfs),('registry-longhorn.json',lh)]:
        private_write(private/name,{'version':1,'users':users})
    svc = kubeops.get('service','lab-policy-internal','lab-policy')
    origin = 'http://'+svc['spec']['clusterIP']+':8100'
    env = 'LAB_STORAGE_SEND_URL='+origin+'/internal/v1/storage/home/observations\nLAB_STORAGE_ORIGIN=lab-storage-observer\n'
    (private/'observer.env').write_text(env)
    (private/'observer.env').chmod(0o600)
    kubeops.get('namespace',NAMESPACE,'default')
    manifest = {'apiVersion':'v1','kind':'List','items':objects()}
    for obj in manifest['items']:
        try:
            old = kubeops.get(obj['kind'],obj['metadata']['name'],obj['metadata'].get('namespace','default'))
        except ValueError as error:
            if 'NotFound' not in str(error):
                raise
        else:
            if old['metadata'].get('labels',{}).get('app.kubernetes.io/managed-by') != LABEL:
                raise ValueError('an observer object name is already owned by another operation')
    data = json.dumps(manifest)
    run_kube(['apply','--dry-run=server','-f','-'],data=data)
    private_write(bundle/'checks/observer-control-plan.json',{'objects':4,'nfs_targets':1,'longhorn_targets':2,
                  'server_dry_run':True,'executed':False})
    if not args.execute:
        print(json.dumps({'prepared':True,'executed':False,'objects':4,'nfs_targets':1,'longhorn_targets':2}))
        return
    run_kube(['apply','-f','-'],data=data)
    for _ in range(40):
        token_object = kubeops.get('secret',TOKEN_NAME,NAMESPACE)
        d = token_object.get('data',{})
        if d.get('token') and d.get('ca.crt'):
            break
        time.sleep(0.25)
    else:
        raise ValueError('observer identity token is not ready; no host install has run')
    server = run_kube(['config','view','--minify','-o','jsonpath={.clusters[0].cluster.server}']).strip()
    if not server.startswith('https://'):
        raise ValueError('Kubernetes API must retain TLS')
    config = {'apiVersion':'v1','kind':'Config','current-context':'observer',
              'clusters':[{'name':'cluster','cluster':{'server':server,'certificate-authority-data':d['ca.crt']}}],
              'users':[{'name':'observer','user':{'token':base64.b64decode(d['token']).decode()}}],
              'contexts':[{'name':'observer','context':{'cluster':'cluster','user':'observer'}}]}
    private_write(private/'longhorn-kubeconfig',config)
    token_path = private/'policy-token'
    token_path.write_text(secret('lab-policy','lab-policy-tokens','storage'))
    token_path.chmod(0o600)
    checks = [('get','persistentvolumes',None,'yes'),('list','replicas.longhorn.io','longhorn-system','yes'),
              ('get','secrets','lab-policy','no'),('create','pods','default','no')]
    results=[]
    for verb, resource, namespace, expected in checks:
        argv=['kubectl','--request-timeout=12s','--kubeconfig',str(private/'longhorn-kubeconfig'),
              'auth','can-i',verb,resource]
        if namespace: argv+=['-n',namespace]
        r=subprocess.run(argv,env=kubeops.ENV,capture_output=True,text=True,timeout=20)
        if r.stdout.strip()!=expected:
            raise ValueError('observer identity permission check failed; credential output omitted')
        results.append({'verb':verb,'resource':resource,'allowed':expected=='yes'})
    private_write(bundle/'checks/observer-control-ready.json',{'objects':4,'identity_read_only':True,
                  'nfs_targets':1,'longhorn_targets':2,'permission_checks':results,'host_installed':False})
    print(json.dumps({'prepared':True,'objects':4,'identity_read_only':True,'host_installed':False}))


if __name__=='__main__':
    try:
        main()
    except Exception:
        raise SystemExit('observer preparation stopped; private details omitted, existing Homes retained')
