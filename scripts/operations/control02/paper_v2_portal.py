"""Roll the reviewed static portal assets without changing the server image or identity config."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

deploy='deployment/lab-portal-candidate'
url='https://coder.lab.apple1ab.site/lab/'
image='localhost/lab-portal@sha256:4fb5a70c19487a77303c7d109ef765eac18b6a933f066c3983bd7b84e05cdf25'
hashes={'index.html':'d5d4260791d5880dcb61df90fe0c75b053eb7fa71b2c603653894f94ad95d9c4',
        'assets/index-C6wCWm4z.js':'319022a024c5fc5c9b1849c87f2c42b2837d80406b6b50a1abfedfea30a4f104',
        'assets/index-CbXY928s.css':'d299046ec83dd52d82e9da7e8afde8cdd6c5a1e7c117f4eaa6f0f9dc88dd47da'}


def k(*args, body=None):
    return subprocess.check_output(['kubectl','-n','lab-portal-candidate',*args],text=True,input=body,timeout=160)


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def fetch(path):
    return subprocess.check_output(['curl','--noproxy','*','-fsS','--max-time','10',url+path])


def verify():
    for path, digest in hashes.items():
        payload=fetch('' if path=='index.html' else path)
        check(hashlib.sha256(payload).hexdigest()==digest,'gateway mismatch '+path)
        if path.endswith('.js'):
            check(b'/apps/lab_papers/' in payload and b'https://cloud.lab.apple1ab.site/' in payload,
                  'cloud link missing')
    print('PASS live portal HTML, JS, CSS and paper target')


def publish(folder):
    state=json.loads(k('get',deploy,'-o','json'))
    old=state['spec']['template']
    spec=old['spec']
    role,=spec['containers']
    check(role['image']==image and role['name']=='portal' and
          state['spec']['strategy']['rollingUpdate']['maxUnavailable']==0,'baseline changed')
    check(b'index-DF2e_bNH.js' in fetch(''),'unexpected live portal')
    meta=json.loads((folder/'build-metadata.json').read_bytes())
    check(meta['environment']=='production' and not meta['fixture_allowed'] and
          meta['source_ref'].startswith('ec50c6cc'),'unexpected build')
    meta['files']=[x for x in meta['files'] if x['path'] in hashes]
    data={'build-metadata.json':json.dumps(meta,indent=2)+'\n'}
    for path, digest in hashes.items():
        raw=(folder/path).read_bytes()
        check(hashlib.sha256(raw).hexdigest()==digest,'asset changed')
        data[Path(path).name]=raw.decode()
    label='portal-r46-319022a024c5'
    config=dict(apiVersion='v1',kind='ConfigMap',metadata={'name':label},immutable=True,data=data)
    if not k('get','configmap',label,'--ignore-not-found','-o','name').strip():
        k('create','-f','-',body=json.dumps(config))
    got=json.loads(k('get','configmap',label,'-o','json'))
    check(got.get('immutable') and got['data']==data,'portal config mismatch')
    prefix='/spec/template/spec/'
    changes=[dict(op='test',path='/spec/template',value=old),
             dict(op='add',path=prefix+'volumes/-',value=dict(name=label,configMap=dict(name=label)))]
    for path in [*hashes,'build-metadata.json']:
        changes.append(dict(op='add',path=prefix+'containers/0/volumeMounts/-',
                            value=dict(name=label,readOnly=True,subPath=Path(path).name,
                                       mountPath='/usr/share/nginx/html/'+path)))
    def patch(ops):
        return json.loads(k('patch',deploy,'--type=json','--patch-file=/dev/stdin','-o','json',
                            body=json.dumps(ops)))['spec']['template']
    new=patch(changes)
    try:
        k('rollout','status',deploy,'--timeout=120s')
        time.sleep(4)
        verify()
    except BaseException:
        patch([dict(op='test',path='/spec/template',value=new),dict(op='replace',path='/spec/template',value=old)])
        k('rollout','status',deploy,'--timeout=120s')
        raise


if __name__=='__main__':
    if sys.argv[1:]==['--verify']:
        verify()
    elif len(sys.argv)==3 and sys.argv[1]=='--publish':
        publish(Path(sys.argv[2]))
    else:
        raise SystemExit('select --verify or --publish DIST')
