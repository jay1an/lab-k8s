"""Only start the recorded R44 acceptance workspace on the inactive pilot version."""
import hashlib
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from urllib.parse import unquote

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_template import marker,old,build,digest,helper,directory,root
from exchange_ready import a,b,ns,claim,prepare,k,get,require
from exchange_pilot import login,api,binding
import exchange_cloud_live as cloud

record=json.loads((root/'target/r44-live.LoLYK9Ot/evidence/workspace-created.json').read_text())
version=json.loads(marker.read_text())
wid=record['id']
route='/api/v2/workspaces/'+wid


def read(s):
    w=api(s,route)
    require(w['name']==record['name']=='r44-cpu-check' and w['owner_id']==b['coder_uuid'] and
            w['template_id']==old['template_id'],'workspace drift')
    return w['latest_build']


def preflight(s):
    require(hashlib.sha256((directory/'lab-policy-helper-r50').read_bytes()).hexdigest()==digest,'helper drift')
    require(version['sha']==hashlib.sha256(build()).hexdigest(),'source mismatch')
    candidate=api(s,'/api/v2/templateversions/'+version['id'])
    require(candidate['name']=='r50-pilot-'+version['sha'][:10] and candidate['job']['status']=='succeeded' and
            candidate['template_id']==old['template_id'],'candidate mismatch')
    require(api(s,'/api/v2/templates/'+old['template_id'])['active_version_id']==old['new_version'],'active changed')
    before=read(s)
    require(before['status']=='stopped' and before['template_version_id'] in (version['id'],old['new_version']),'not stopped')
    params={row['name']:row['value'] for row in api(s,'/api/v2/workspacebuilds/'+before['id']+'/parameters')}
    require(all(params.get(key)==value for key,value in dict(cpu='1',memory='2',gpu_count='0',host='auto').items()),'parameters')
    s.headers['X-CSRF-Token']=unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
    require(not pods(),'workspace has pods')
    print('PASS stopped R44 CPU workspace, inactive pilot version and helper digest')


def pods():
    return get('pods','-n',ns,'-l','lab.example/workspace-id='+wid)['items']


def exchange(pod,persistent=False):
    spec=pod['spec']
    dev,=[c for c in spec['containers'] if c['name']=='dev']
    mount,=[m for m in dev['volumeMounts'] if m['mountPath']=='/exchange']
    vol,=[v for v in spec['volumes'] if v['name']==mount['name']]
    require(mount['subPath']=='files' and vol['persistentVolumeClaim']['claimName']==claim and
            spec['securityContext']['runAsUser']==b['posix_uid'],'unexpected exchange mount')
    def run(code,*args):
        return k('-n',ns,'exec',pod['metadata']['name'],'-c','dev','--','python3','-IB','-c',code,*args)
    def roundtrip(filename,expected,session,url):
        require(re.fullmatch('r50-pilot-[a-f0-9]{24}.bin',filename),'marker')
        actual=run('import hashlib,sys;print(hashlib.sha256(open("/exchange/"+sys.argv[1],"rb").read()).hexdigest())',filename)
        require(actual==expected,'Cloud to Coder mismatch')
        back='r50-coder-'+secrets.token_hex(12)+'.bin'
        sha=run('import os,sys,hashlib;data=os.urandom(65541);f=open("/exchange/"+sys.argv[1],"xb");f.write(data);f.close();print(hashlib.sha256(data).hexdigest())',back)
        try:
            for _ in range(5):
                response=session.get(url+back,allow_redirects=False,timeout=20)
                if response.status_code==200:
                    break
                time.sleep(2)
            require(response.status_code==200 and hashlib.sha256(response.content).hexdigest()==sha,'Coder to Cloud mismatch')
            print('PASS /exchange and 我的实验文件 in both directions')
        finally:
            run('import os,sys,hashlib;p="/exchange/"+sys.argv[1];assert hashlib.sha256(open(p,"rb").read()).hexdigest()==sys.argv[2];os.unlink(p)',back,sha)
    cloud.test(roundtrip=roundtrip,persistent=persistent)


def trial(s, normal_start=False,persistent=False,rapid_restart=False):
    live=subprocess.check_output(['kubectl','-n','lab-coder-official','exec','deploy/coder','--','cat',helper],timeout=30)
    require(hashlib.sha256(live).hexdigest()==digest,'installed digest')
    body=dict(transition='start')
    if normal_start:
        require(read(s)['template_version_id']==version['id'],'last version is not the pilot')
        print('Checking ordinary start without a version override')
    else:
        body['template_version_id']=version['id']
    started=api(s,route+'/builds',body)
    print('Pilot start requested')
    try:
        for _ in range(85):
            current=read(s)
            require(current['id']==started['id'] and current['template_version_id']==version['id'],'changed build')
            if current['job']['status'] in ('failed','canceled'):
                print('Pilot build failed',started['id'])
                logs=api(s,'/api/v2/workspacebuilds/'+started['id']+'/logs')
                if any('volume-claim-binding' in line['output'] and claim in line['output'] for line in logs):
                    raise SystemExit('Runtime denied the pilot exchange claim')
                raise SystemExit('start failed, inspect Coder job')
            if current['status']=='running' and any(agent['status']=='connected'
                    for r in current['resources'] for agent in r.get('agents') or []):
                pod,=pods()
                exchange(pod,persistent)
                return
            time.sleep(2)
        raise SystemExit('agent timeout')
    finally:
        current=read(s)
        require(current['id']==started['id'],'another build has taken over')
        if current['status']!='stopped':
            stop=api(s,route+'/builds',dict(transition='stop'))
            for _ in range(75):
                current=read(s)
                require(current['id']==stop['id'] and current['status']!='failed','stop changed or failed')
                if current['status']=='stopped' and not pods():
                    print('PASS pilot stopped and Pod gone')
                    break
                time.sleep(2)
            else:
                raise SystemExit('stop timeout')
            if not rapid_restart or sys.exc_info()[0] is not None:
                for _ in range(40):
                    usage=api(s,'/api/v2/lab/platform/me')['usage']
                    if all(usage[row][key]==0 for row in ('usage','reserved')
                           for key in ('cpu_millicores','memory_bytes','workspaces')):
                        print('PASS pilot capacity released')
                        break
                    time.sleep(3)
                else:
                    raise SystemExit('pilot capacity not released after stop')


if __name__=='__main__':
    require(sys.argv[1:] in (['--check'],['--trial'],['--normal']),'select --check, --trial or --normal')
    binding()
    prepare()
    cloud.probe()
    with login(a) as s:
        preflight(s)
        if sys.argv[1]!='--check':
            trial(s, normal_start=sys.argv[1]=='--normal')
