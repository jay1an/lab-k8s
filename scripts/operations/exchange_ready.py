"""Post only the verified R44 volume, then validate the private DAV candidate."""
import base64
import json
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import time

import requests
import yaml

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_volume import phase, volume, ns, b, sid, a, claim, publisher, path, root, k, get, require, nc

directory=path.parent
cloud=root/'deploy/coder-candidate/r50/cloud'
sys.path.insert(0,str(cloud/'tools'))
import exchange_ctl as ctl
state=directory/'dav'


def evidence():
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','wrong cluster')
    require(directory.stat().st_mode & 0o077 == 0,'private directory required')
    require(phase() in ('pending','ready'),'inactive binding')
    uid,handle=volume()
    expected=dict(binding=b,namespace=ns,claim=claim,pvc_uid=uid,volume_handle=handle)
    require(json.loads((directory/'volume.json').read_text())==expected,'changed volume')
    ex=dict(storage_id=sid,claim=claim,posix_uid=b['posix_uid'],capacity_bytes=10737418240,
            generation=b['generation'],phase='ready',pvc_uid=uid,volume_handle=handle)
    body=dict(ex,namespace=ns,coder_uuid=a['coder_user_id'])
    del body['phase']
    verified=json.loads((directory/'verified.json').read_text())
    require(verified==dict(publishable=True,problems=[],ready={'exchange':ex},policy_observation=body),
            'bootstrap evidence mismatch')
    for kind,name in [('pod','exchange-bootstrap-'+sid),('rolebinding','lab-exchange-publisher'),
                      ('rolebinding','lab-exchange-dav-publisher')]:
        require(not k('get',kind,name,'-n',ns,'--ignore-not-found','-o','name'),'temporary resource remains')
    return ex,body


def observe(body,apply):
    token=base64.b64decode(k('-n','lab-policy','get','secret','lab-policy-tokens','-o',
                             'jsonpath={.data.storage}')).decode().strip()
    cmd=['kubectl','-n','lab-policy','port-forward','--address=127.0.0.1','service/lab-policy-internal',':8100']
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,text=True) as proc, requests.Session() as session:
        try:
            require(select.select([proc.stdout],[],[],15)[0],'port forward timeout')
            match=re.match(r'Forwarding from 127\.0\.0\.1:(\d+) -> ',proc.stdout.readline())
            require(match and token,'internal port unavailable')
            url='http://127.0.0.1:'+match[1]+'/internal/v1/storage/exchange/'
            session.trust_env=False
            session.headers['Authorization']='Bearer '+token

            def api(method,route,data=None):
                require(proc.poll() is None,'forward closed')
                r=session.request(method,url+route,json=data,timeout=10,allow_redirects=False)
                require(r.status_code==200,method+' Policy HTTP '+str(r.status_code))
                return r.json()

            def check():
                row=api('GET','bindings/'+sid)
                want=dict(b,issuer=nc['ISS'],subject=a['idp_user_id'],namespace=ns,claim=claim,
                          identity_active=True,group_present=True,manual_revoked=False)
                for key,val in want.items():
                    require(row.get(key)==val,'Policy mismatch '+key)
                print('Policy',row['phase'])
                return row

            row=check()
            if row['phase']=='pending' and apply:
                require(not row['pvc_uid'] and not row['volume_handle'] and phase()=='pending','unexpected pending')
                require(volume()==(body['pvc_uid'],body['volume_handle']),'volume drift')
                require(api('POST','observations',body)==b,'unexpected response')
                row=check()
            require(row['phase']=='ready' and all(row[key]==body[key] for key in ('pvc_uid','volume_handle')),
                    'not ready on original volume')
        finally:
            proc.terminate()
    for _ in range(30):
        if phase()=='ready':
            return
        time.sleep(2)
    raise SystemExit('Runtime still pending')


def prepare(apply=False):
    os.umask(0o077)
    ex,body=evidence()
    observe(body,apply)
    return plan(ex)


def plan(ex):
    """Render after the caller has verified the current Policy and PVC receipt."""
    record,anchor=directory/'ready.json',directory/'expected.json'
    for file,obj in [(record,dict(binding=b,namespace=ns,ready=dict(exchange=ex))),
                     (anchor,dict(binding=b,namespace=ns,exchange=ex))]:
        if not file.exists():
            file.write_text(json.dumps(obj))
        require(json.loads(file.read_text())==obj,'stale DAV inputs')
    if not state.exists():
        ctl.render_single(record,anchor,cloud/'examples/options.production.json',state)
    result=ctl.verify_single(state,record,anchor)
    require(result['ok'],result['errors'])
    print('PASS Policy, Runtime and verified DAV plan on original PVC')
    return yaml.safe_load((state/'manifests/deployment.yaml').read_text())


if __name__=='__main__':
    require(sys.argv[1:] in ([],['--observe']),'usage: exchange_ready.py [--observe]')
    deployment=prepare(len(sys.argv)==2)
    with publisher(dav=True) as actor:
        print(k(*actor,'create','--dry-run=server','-f','-',obj=deployment))
