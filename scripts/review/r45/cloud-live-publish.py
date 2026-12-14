"""Explicit live canary. Only R44 writes synthetic objects. Validate and remove our own exact bytes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import time
import uuid
from xml.etree import ElementTree as ET

base = Path(__file__).resolve().parents[2]
access = runpy.run_path(str(base/'operations/nextcloud-library-verify.py'))
pilot = access['pilot']
check = pilot['check']
libs = ('datasets','models')


def login(account, callback):
    def session(s, info):
        uid = pilot['mapped'](1, account['idp_user_id'])
        check(uid==info['id'] and set(info['groups'])=={access['student']},'Role mismatch')
        token=s.get(pilot['NC']+'/csrftoken',timeout=15,allow_redirects=False)
        token.raise_for_status()
        s.headers.update(requesttoken=token.json()['token'])
        def dav(method,path,**options):
            return s.request(method,pilot['NC']+'/remote.php/dav/files/'+uid+'/'+path,
                             timeout=20,allow_redirects=False,**options)
        callback(dav)
    check(pilot['login'](account,1,pilot['NC']+'/apps/user_oidc/code',session),'Login refused')


def kubectl(*args):
    return subprocess.check_output(['kubectl','--request-timeout=12s',*args],timeout=20)


def check_workspaces(data):
    count=0
    for pod in json.loads(kubectl('get','pods','-A','-o','json'))['items']:
        ns=pod['metadata']['namespace']
        if not ns.startswith('coder-u-') or pod['status']['phase']!='Running':
            continue
        for c in pod['spec']['containers']:
            mounts={v['mountPath'] for v in c.get('volumeMounts',[]) if v.get('readOnly')}
            if c['name']!='dev' or not {'/datasets','/models'} <= mounts:
                continue
            for path,body in data.items():
                result=kubectl('-n',ns,'exec',pod['metadata']['name'],'-c','dev','--','sha256sum','/'+path)
                check(result.split()[0].decode()==hashlib.sha256(body).hexdigest(),'Workspace digest mismatch')
            count+=1
    check(count>0,'No mounted workspace')
    print('PASS: both file hashes in',count,'running workspaces',flush=True)


def main():
    socket.getaddrinfo=pilot['resolve']
    test=json.loads(pilot['ACCOUNT'].read_text())
    check(test['username']==pilot['PILOT_NAME'] and os.getuid()!=0,'Wrong acceptance identity')
    reader=next(a for a,_ in access['accounts']() if a['username']=='r22b')
    name='r45-canary-'+uuid.uuid4().hex+'.txt'
    data={lib+'/'+name:(lib+' '+name+'\n').encode() for lib in libs}
    print('Temporary check',name,flush=True)
    for path in data:
        check(not os.path.lexists(Path('/mnt/nas')/path),'Name already in use')
    def upload(dav):
        written={}
        try:
            for path,body in data.items():
                src='Library%20Uploads/'+path
                response=dav('PUT',src,data=body,headers={'If-None-Match':'*','Content-Type':'text/plain'})
                check(response.status_code==201,'Upload HTTP '+str(response.status_code))
                written[src]=body
            print('Uploads 201, waiting for timer',flush=True)
            start=time.monotonic()
            while time.monotonic()-start<210:
                for path in data:
                    receipt='Library%20Uploads/results/'+path+'.json'
                    if receipt in written:
                        continue
                    result=dav('GET',receipt)
                    if result.status_code==200:
                        check(result.json()['status']=='published' and result.json()['path']==name,'Unexpected receipt')
                        written[receipt]=result.content
                if len(written)==4 and all(dav('GET',path).content==body for path,body in data.items()):
                    break
                time.sleep(5)
            else:
                raise RuntimeError('Timed out waiting for publication')
            print('PASS: both publication receipts after',round(time.monotonic()-start),'seconds',flush=True)
            def read(other):
                for path,body in data.items():
                    response=other('GET',path)
                    check(response.status_code==200 and response.content==body,'Cross-user read mismatch')
            login(reader,read)
            print('PASS: r22b read both exact payloads',flush=True)
            check_workspaces(data)
        finally:
            for path,body in written.items():
                meta=dav('PROPFIND',path,headers={'Depth':'0'},
                         data=b'<d:propfind xmlns:d="DAV:"><d:prop><d:getetag/></d:prop></d:propfind>')
                check(meta.status_code==207,'Cannot determine DAV version')
                tag=ET.fromstring(meta.content).findtext('.//{DAV:}getetag')
                result=dav('GET',path)
                check(result.status_code==200 and result.content==body and tag,
                      'Unexpected source or receipt, no cleanup')
                check(dav('DELETE',path,headers={'If-Match':tag}).status_code==204,
                      'Canary inbox cleanup failed')
            for path,body in data.items():
                target=Path('/mnt/nas')/path
                if target.exists():
                    check(target.resolve()==target and target.read_bytes()==body,'Unexpected target, retained')
                    target.unlink()
            print('Cleaned up synthetic canary files',flush=True)
    login(test,upload)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',required=True,action='store_true')
    parser.parse_args()
    main()
