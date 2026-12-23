"""Publish a clean portal build. Only the active HTML and metadata change in place.
Keep old content-addressed files so browsers with a cached page can still load them.
"""
import copy
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from release_bundle import k,sha,require,deploy,current

ns='lab-portal-candidate'
image='localhost/lab-portal@sha256:4fb5a70c19487a77303c7d109ef765eac18b6a933f066c3983bd7b84e05cdf25'
prefix='/usr/share/nginx/html/'
metadata='build-metadata.json'
portal='https://coder.lab.apple1ab.site/lab/'
base_files={'index.html',metadata}


def build(folder,revision,expected):
    meta=json.loads((folder/metadata).read_bytes())
    require(re.fullmatch(r'[0-9a-f]{40}',revision) and meta['source_ref']==revision and
            meta['product']=='lab-portal' and meta['git_available'] and meta['source_verified'] and
            meta['dirty'] is False and meta['fixture_allowed'] is False and meta['environment']=='production'
            and meta['config']==dict(base='/lab/',api_base='/api/v2/lab/platform',
                coder_access_url='https://coder.lab.apple1ab.site',coder_app_hostname='*.apps.lab.apple1ab.site'),
            'unverified portal build')
    meta['files']=[f for f in meta['files'] if not f['path'].endswith('.map')]
    files={metadata:json.dumps(meta,indent=2)+'\n'}
    for entry in meta['files']:
        path=entry['path']
        require(path not in files and (path=='index.html' or re.fullmatch(r'assets/index-[\w-]+\.(js|css)',path)),'unexpected file')
        content=(folder/path).read_bytes()
        require(len(content)==entry['bytes'] and sha(content)==entry['sha256'],'build changed')
        files[path]=content.decode()
    require(len(files)==4 and 'index.html' in files,'missing assets')
    js,=[path for path in files if path.endswith('.js')]
    css,=[path for path in files if path.endswith('.css')]
    html=files['index.html']
    require(sha(files[js].encode())==expected and all('/lab/'+p in html for p in (js,css))
            and 'lab_papers' not in files[js] and 'https://cloud.lab.apple1ab.site/' in files[js]
            and len(json.dumps(files,ensure_ascii=False).encode())<970000,'portal signature mismatch')
    return files


def fetch(path):
    return subprocess.check_output(['curl','--noproxy','*','--max-time','12','--fail','--silent',
        '--show-error','--header','Cache-Control: no-cache',portal+('' if path=='index.html' else path)])


def publish(folder,revision,digest,series,prior,check,mode):
    require(mode in ('--check','--release','--verify') and re.fullmatch('r[0-9]+[a-z]?',series),'unknown mode')
    files=build(folder,revision,digest)
    data={Path(key).name:value for key,value in files.items()}
    label='portal-'+series+'-'+sha(files[metadata].encode())[:12]
    body=dict(apiVersion='v1',kind='ConfigMap',metadata=dict(name=label,namespace=ns),immutable=True,data=data)
    before=current(ns,ns)
    after=copy.deepcopy(before)
    spec=after['spec']
    c,=spec['containers']
    require(c['name']=='portal' and c['image']==image and spec.get('automountServiceAccountToken') is False,'portal changed')
    mounts=c['volumeMounts']
    existing={m['mountPath'][len(prefix):]:m for m in mounts if m['mountPath'].startswith(prefix)}
    previous=existing['index.html']['name']
    require(previous in {label,prior} and existing[metadata]['name']==previous
            and existing['identity-config.json']['name']=='portal-identity','portal configuration changed')
    def verify():
        for path,content in files.items():
            require(fetch(path)==content.encode(),'live asset mismatch '+path)
        print('PASS served portal and asset hashes',label)
        check()
    if previous==label or mode=='--verify':
        require(previous==label,'not deployed')
        return verify()
    old=json.loads(k('-n',ns,'get','cm',previous,'-o','json'))
    require(old['immutable'] and old['data']['index.html'].encode()==fetch('index.html'),'current page changed')
    for path,content in files.items():
        if path in base_files:
            m=existing[path]
            require(m['readOnly'] and m['subPath']==path,'unexpected portal mount')
            m['name']=label
        elif path in existing:
            require(fetch(path)==content.encode(),'asset name collision')
        else:
            mounts.append(dict(name=label,mountPath=prefix+path,subPath=Path(path).name,readOnly=True))
    spec['volumes'].append(dict(name=label,configMap=dict(name=label)))
    saved=k('-n',ns,'get','cm',label,'--ignore-not-found','-o','json')
    if not saved:
        saved=k('create','--dry-run='+('server' if mode=='--check' else 'none'),'-f','-','-o','json',obj=body)
    created=json.loads(saved)
    require(created['immutable'] and created['data']==data and not created.get('binaryData'),'config map drift')
    print('PASS verified immutable assets',label)
    deploy(ns,ns,before,after,verify,dry=True)
    if mode=='--release':
        deploy(ns,ns,before,after,verify)
