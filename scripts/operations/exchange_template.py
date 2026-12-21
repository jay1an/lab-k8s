"""Prepare an inactive CPU template version, using the R50 helper only for the pilot UUID."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import time
import uuid

import requests

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_ready import root, directory, b, require, prepare
from exchange_pilot import base, binding
from exchange_dav_live import probe
sys.path.insert(0,str(root/'deploy/coder-candidate/platform/cpu-pilot'))
import trial_support

archive=root/'target/review-r42f.GYUaGqlH/source/deploy/candidate-artifacts/r42-domain-templates/dist/lab-cpu-small.tar.gz'
old=json.loads((root/'target/prepare-r42-window.t2AuS33L/checks/active-templates.json').read_text())['lab-cpu-small']
marker=directory/'cpu-version.json'
helper='/opt/lab/runtime/bin/lab-policy-helper-r50'
digest='118582555540368767cbdde724fb7a274e77179b8ea636aee693887a807dbaf7'


def build():
    require(hashlib.sha256(archive.read_bytes()).hexdigest()=='be00ebc76e0289c665cee315c0650a64202cceddad86b0e3bf8f31fb9c0b0198','CPU source drift')
    tf=(root/'deploy/coder-pilot/workspace/main.tf').read_text()
    require(hashlib.sha256(tf.encode()).hexdigest()=='b09eb72e29dda68248a764ec972a3f160ed4af7cd59ef7c76df3a6096f4b972e','template drift')
    pilot='data.coder_workspace_owner.current.id == "'+str(uuid.UUID(b['coder_uuid']))+'"'
    tf=tf.replace('program = [var.lab_policy_helper]',f'program = [{pilot} ? "{helper}" : var.lab_policy_helper]')
    tf=tf.replace('var.enable_exchange && local.gate_enabled',f'var.enable_exchange && {pilot} && local.gate_enabled')
    require(tf.count(pilot)==2,'pilot restriction')
    out=io.BytesIO()
    with tarfile.open(archive) as src, tarfile.open(fileobj=out,mode='w') as dest:
        for item in src:
            if item.name=='main.tf':
                item.size=len(tf.encode())
                dest.addfile(item,io.BytesIO(tf.encode()))
            else:
                dest.addfile(item,src.extractfile(item) if item.isfile() else None)
    return out.getvalue()


def stage(token,body,old=old,marker=marker,name='lab-cpu-small',prefix='r50-pilot-', existing_exchange=False):
    s=requests.Session()
    s.trust_env=False
    s.headers['Coder-Session-Token']=token
    def api(path,expected=200,data=None):
        kwargs={'data':body,'headers':{'Content-Type':'application/x-tar'}} if path=='files' else {'json':data}
        r=s.request('GET' if expected==200 else 'POST',base+'/api/v2/'+path,timeout=30,allow_redirects=False,**kwargs)
        require(r.status_code==expected,path.split('/')[0]+' HTTP '+str(r.status_code))
        return r.json()
    def values(vid):
        rows=api('templateversions/'+vid+'/variables')
        require(not any(r['sensitive'] for r in rows),'protected variable')
        return {r['name']:r['value'] for r in rows}
    def active():
        t=api('templates/'+old['template_id'])
        require(t['name']==name and t['active_version_id']==old['new_version'],'active CPU changed')
    require(any(r['name']=='owner' for r in api('users/me')['roles']),'maintenance identity')
    active()
    vid=old['new_version']
    job=api('templateversions/'+vid)['job']
    inputs=values(vid)
    require(inputs.get('enable_exchange')==('true' if existing_exchange else None) and inputs['coder_access_host']=='coder.lab.apple1ab.site','baseline')
    inputs['enable_exchange']='true'
    sha=hashlib.sha256(body).hexdigest()
    if not marker.exists():
        file=str(uuid.UUID(api('files',201)['hash']))
        result=api('organizations/'+job['organization_id']+'/templateversions',201,
            dict(template_id=old['template_id'],name=prefix+sha[:10],storage_method='file',
                 file_id=file,provisioner='terraform',tags=job['tags'],
                 user_variable_values=[dict(name=k,value=v) for k,v in inputs.items()]))
        with marker.open('x') as f:
            json.dump(dict(id=result['id'],sha=sha,original=vid),f)
    data=json.loads(marker.read_text())
    require(data['sha']==sha and data['original']==vid,'old candidate')
    new=data['id']
    for _ in range(80):
        v=api('templateversions/'+new)
        status=v['job']['status']
        if status not in ('pending','running'):
            break
        time.sleep(2)
    active()
    require(status=='succeeded' and v['template_id']==old['template_id'],'import '+status)
    require(values(new)==inputs,'variables changed')
    for ident in (new,vid):
        require({r['name'] for r in api('templateversions/'+ident+'/rich-parameters')}==
                ({'cpu','environment','gpu_count','memory','host'} | ({'gpu_type_id'} if name=='lab-gpu-t4' else set())),'parameter change')
    print('PASS inactive '+name+' version. Existing template unchanged.')


if __name__=='__main__':
    require(sys.argv[1:] in (['--build'],['--stage']),'choose --build or --stage')
    os.umask(0o077)
    body=build()
    (directory/'cpu.tar').write_bytes(body)
    if sys.argv[1]=='--stage':
        binding()
        prepare()
        probe()
        for folder in ('private','evidence'):
            (directory/folder).mkdir(exist_ok=True)
        with trial_support.maintenance(directory) as token:
            stage(token,body)
