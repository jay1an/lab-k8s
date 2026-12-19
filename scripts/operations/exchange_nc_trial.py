"""Two synthetic identities on loopback Nextcloud with independent temporary RWX volumes."""
import hashlib
import html
import json
import re
import secrets
import sys
import tarfile
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
from contextlib import ExitStack
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exchange_revoke import revoke
import exchange_trial as trial
import exchange_trial_web as web
from exchange_cache import DAV
from exchange_trial import check
from exchange_trial_web import support

NAME = '我的实验文件'


def login(case, row):
    session = requests.Session()
    session.trust_env = False
    url = case.base + '/login'
    page = session.get(url, timeout=15)
    token = html.unescape(re.search(r'data-requesttoken="([^"]+)"',page.text)[1])
    result = session.post(url, data=dict(user=row['user'],password=row['pw'],requesttoken=token),
                          headers={'Origin':case.base,'requesttoken':token},timeout=15, allow_redirects=False)
    check(result.status_code in (302,303,301) and 'login' not in result.headers['Location'], 'login '+str(result.status_code)+urllib.parse.urlsplit(result.headers.get('Location','')).path)
    csrf = session.get(case.base+'/csrftoken',timeout=10).json()['token']
    session.headers.update({'requesttoken':csrf, 'OCS-APIRequest':'true'})
    return session


def request(row, method, path, **kw):
    return row['session'].request(method,path,allow_redirects=False,timeout=25,**kw)


def visible(row, expected):
    r = request(row,'PROPFIND',row['root'],headers={'Depth':'1'})
    check(r.status_code==207, 'root listing '+str(r.status_code))
    paths = [urllib.parse.unquote(el.text).rstrip('/').split('/')[-1]
             for el in ET.fromstring(r.content).iter('{DAV:}href')]
    check(paths.count(NAME)==int(expected),'mount visibility '+row['user'])


def setup(stack,work,rows,ca):
    suite=web.nc.NextcloudExchangeTest()
    suite.ca=ca
    suite.bundle=support.trust_bundle(ca,work/'bundle.crt')
    case=suite._case()
    stack.callback(case.cleanup)
    case.setup()
    print('Nextcloud',json.loads(case.occ('status','--output=json').stdout)['versionstring'])
    for i,r in enumerate(rows):
        r['user']='nc-'+str(i+1)
        r['pw']=secrets.token_urlsafe(22)
        suite._add_user(case,r['user'],r['pw'])
        r['root']=case.base+'/remote.php/dav/files/'+r['user']+'/'
        r['path']=r['root']+urllib.parse.quote(NAME)+'/'
    case.occ('config:system:set','default_certificates_bundle_path','--value',str(suite.bundle))
    case.occ('config:system:set','allow_local_remote_servers','--value','true','--type','boolean')
    case.occ('security:certificates:import',str(ca))
    suite._restart_nextcloud(case)
    for r in rows:
        r['session']=stack.enter_context(login(case,r))
        visible(r,False)
    print('PASS cookie sessions with no initial mount',len(rows))
    return case, suite._occ(case)


def read(row, payload):
    result=request(row,'GET',row['path']+'same.bin')
    check(result.status_code==200 and result.content==payload,'readback '+row['user'])


def exercise(stack,work,rows,ca):
    case,occ=setup(stack,work,rows,ca)
    a,b=rows
    for i,r in enumerate(rows):
        r['payload']=secrets.token_bytes(1048591+i)
        web.send(r['ws'],'/exchange/same.bin',r['payload'])
        result=support.nc.apply_mount(occ,r['state'])
        check(result['user']==r['user'] and result['mount']==NAME,'binding')
        r['mount_id']=result['mount_id']
        visible(r,True)
        if i==0:
            visible(b,False)
        read(r,r['payload'])
        check(request(r,'PUT',r['path']+'cloud.bin',data=r['payload'][::-1]).status_code==201,'upload')
        check(web.remote(r['ws'],"import sys;sys.stdout.buffer.write(open('/exchange/cloud.bin','rb').read())")
              ==r['payload'][::-1],'workspace bytes')
        print('PASS individual listing and both directions',r['user'])
    for r,other in [(a,b),(b,a)]:
        codes=[]
        for method in ('GET','PUT','DELETE'):
            result=request(r,method,other['path']+'same.bin',data=b'wrong' if method=='PUT' else None)
            codes.append(result.status_code)
            check(result.status_code in (401,403,404),'foreign '+method+' '+str(result.status_code))
        print('PASS cross-account GET PUT DELETE denied',r['user'],codes)
        read(other,other['payload'])
    for r in rows:
        r['ws_stack'].close()
        read(r,r['payload'])
    print('PASS both simulated workspaces stopped, files still accessible')
    old=json.loads((a['state']/'nextcloud-credential.json').read_text())
    endpoint=a['url']+'/nc-1/'+'1'*32+'/same.bin'
    def direct():
        with requests.Session() as s:
            s.trust_env=False
            return s.get(endpoint,auth=(old['username'],old['password']),verify=str(ca),timeout=10).status_code
    check(direct()==200,'previous credential')
    # Lose the first delete request and the second reply. Do not re-enable the credential.
    def publish(auth):
        web.remote(a['dav'],"""import sys,os,json
p='/tmp/auth'
old=json.load(open(p))
data=json.load(sys.stdin)
assert all(old[k]==data[k] for k in ('storage_id','nc_uid'))
assert old==data or (old['enabled'] and old['generation']+1==data['generation'])
os.umask(0o077)
with open(p+'.new','w') as f: json.dump(data,f)
os.replace(p+'.new',p)""",json.dumps(auth).encode())
    calls=[]
    def interrupted(args):
        if args[0]=='files_external:delete':
            calls.append(direct())
            if len(calls)==1:
                raise TimeoutError('request lost')
            occ(args)
            raise TimeoutError('reply lost')
        return occ(args)
    params=(a['state'],1,a['mount_id'],support.ctl,interrupted,publish,lambda:direct()==401)
    try:
        revoke(*params,delays=())
    except RuntimeError as exc:
        check('incomplete' in str(exc) and direct()==401,'retry exhausted')
    else:
        raise RuntimeError('missing failure alert')
    job=revoke(*params)
    check(job['attempts']==3 and job['phase']=='complete' and calls==[401,401],'resume')
    check(revoke(*params)['phase']=='complete' and len(calls)==2,'repeat')
    print('PASS failed delete, exhausted retry alert, resume, missing reply, idempotent cleanup')
    check(not support.nc.verify_mount(occ,a['state'])['mount_present'],'revoked')
    visible(a,False)
    oldlink=a['path']+'same.bin'
    codes=[request(a,m,oldlink,data=b'invalid' if m=='PUT' else None).status_code for m in ('GET','PUT')]
    print('Mount removed, old session GET PUT',codes)
    check(codes[0]==404 and codes[1] in (403,404,409),'old session')
    fresh=dict(a,session=stack.enter_context(login(case,a)))
    visible(fresh,False)
    check(request(fresh,'GET',oldlink).status_code==404,'new session')
    visible(b,True)
    read(b,b['payload'])
    check(request(b,'PUT',b['path']+'after.txt',data=b'still active').status_code==201,'other write')
    check(web.remote(b['dav'],"print(open('/data/after.txt').read())")==b'still active\n','other storage')
    check(web.remote(a['dav'],"import sys;sys.stdout.buffer.write(open('/data/same.bin','rb').read())")
          ==a['payload'],'retained bytes')
    print('PASS new session, other account read/write, revoked volume retained')
    # Compare the other ordering using only the second disposable account.
    cred=json.loads((b['state']/'nextcloud-credential.json').read_text())
    url=b['url']+'/nc-2/'+'2'*32+'/same.bin'
    def second_direct():
        with requests.Session() as s:
            s.trust_env=False
            return s.get(url,auth=(cred['username'],cred['password']),verify=str(ca),timeout=10).status_code
    check(second_direct()==200,'second credential')
    check(support.nc.remove_mount(occ,b['state'])['removed'],'second unmount')
    try:
        link=b['path']+'same.bin'
        statuses=[request(b,m,link,data=b'invalid' if m=='PUT' else None).status_code for m in ('GET','PUT')]
        remaining=second_direct()
        print('Unmount first: old session GET PUT, direct credential',statuses,remaining)
        check(statuses==[404,404],'second old session')
        visible(b,False)
    finally:
        support.ctl.revoke_state(b['state'])
        web.send(b['dav'],'/tmp/auth',(b['state']/'auth.json').read_bytes())
    check(second_direct()==401,'second credential still usable')
    check(not support.nc.verify_mount(occ,b['state'])['mount_present'],'second revoked')
    check(web.remote(b['dav'],"import sys;sys.stdout.buffer.write(open('/data/same.bin','rb').read())")
          ==b['payload'],'second retained bytes')
    print('PASS second credential disabled, volume retained')


def run(rows):
    with ExitStack() as stack:
        work=Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/dev/shm')))
        ca=web.configure(stack,work,rows,binary())
        exercise(stack,work,rows,ca)


def binary():
    root=trial.ROOT/'target/r50-dav.AfUwUTP1'
    def blob(digest):
        p=root/'oci/blobs/sha256'/digest.split(':')[1]
        check('sha256:'+hashlib.sha256(p.read_bytes()).hexdigest()==digest,'image digest')
        return p
    manifest=json.loads(blob(DAV.split('@')[1]).read_text())
    layer,=manifest['layers']
    binary=root/'context/bin/exchange-dav'
    with tarfile.open(blob(layer['digest'])) as tar:
        check(tar.extractfile('exchange-dav').read()==binary.read_bytes(),'DAV binary mismatch')
    return binary


if __name__=='__main__':
    binary()
    trial.run(None, exercise=run)
