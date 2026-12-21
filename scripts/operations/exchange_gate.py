"""Install only R50 volume admission, nondefault Retain class and unbound service accounts."""
import json
import subprocess
import sys
import time
import runpy
import yaml
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_release import root, k, get, require, release

base=root/'deploy/lab-runtime/r50-exchange-pilot'
contract=runpy.run_path(str(root/'deploy/platform/exchange_longhorn/contract.py'))


def create(obj):
    kind,name=obj['kind'],obj['metadata']['name']
    ns=obj['metadata'].get('namespace')
    existing=k('get',kind,name,*(['-n',ns] if ns else []),'--ignore-not-found','-o','json')
    if not existing:
        print(k('create','-f','-',obj=obj))
    else:
        old=json.loads(existing)
        for key in obj.keys()-{'metadata'}:
            require(obj[key]==old.get(key),'existing '+name+' differs in '+key)
        require(all(old['metadata'].get('labels',{}).get(a)==b for a,b in obj['metadata'].get('labels',{}).items()),'label mismatch')


selected_student=None


def pilot():
    if selected_student is not None:
        return owned_namespace(selected_student)
    a=json.loads((root/'target/r44-live.LoLYK9Ot/private/account.json').read_text())
    require(a['username']=='r44qaabf396','pilot')
    return owned_namespace(a)


def owned_namespace(a):
    ns='coder-u-'+a['coder_user_id']
    meta=get('ns',ns)['metadata']
    require(meta['labels']['lab.example/managed-by']=='lab-runtime' and
            meta['labels']['lab.example/owner-id']==a['coder_user_id'],'owner')
    return a,ns


def install():
    a,ns=pilot()
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    for app in ('lab-policy','lab-runtime'):
        release(app,False)
    hook=yaml.safe_load((base/'webhook.yaml').read_text())
    live=get('validatingwebhookconfiguration','lab-runtime-workspace')
    cfg=live['webhooks'][0]['clientConfig']
    for w in hook['webhooks']:
        require(w['clientConfig']['service']==cfg['service'] and cfg['caBundle'],'hook service')
        w['clientConfig']['caBundle']=cfg['caBundle']
    create(hook)
    candidate=contract['pending_pvc']({'binding':dict(storage_id='0'*32,coder_uuid=a['coder_user_id'],
                nc_uid='dry-run',posix_uid=31011,generation=1,enabled=True)},True)
    for _ in range(10):
        result=subprocess.run(['kubectl','create','--dry-run=server','-f','-'],text=True,
                              input=json.dumps(candidate),capture_output=True,timeout=15)
        if result.returncode and 'exchange-pvc.lab-runtime.lab.example" denied' in result.stderr:
            print('PASS live admission denied unbound PVC dry run')
            break
        time.sleep(1)
    else:
        raise SystemExit('admission not confirmed: '+result.stderr[:260])
    create(contract['storage_class']())
    create(dict(apiVersion='v1',kind='Namespace',metadata=dict(name='lab-publisher',labels={'pod-security.kubernetes.io/enforce':'restricted','lab.example/purpose':'exchange'})))
    for name in ['exchange','exchange-dav']:
        create(dict(apiVersion='v1',kind='ServiceAccount',metadata=dict(namespace='lab-publisher',name=name),automountServiceAccountToken=False))


if __name__=='__main__':
    install()
