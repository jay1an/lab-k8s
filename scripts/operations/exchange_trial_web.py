"""Exercise only the disposable volumes owned by exchange_trial.py."""
import json
import os
import re
import secrets
import subprocess as sp
import sys
import tempfile
import time
import urllib.parse
from contextlib import ExitStack
from pathlib import Path

import requests
sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_trial import ROOT, NS, get, k, check, IMAGE
sys.path[:0]=[str(ROOT/'deploy/coder-candidate/r50/cloud/tests'),str(ROOT/'deploy/platform')]
import support
import test_nextcloud as nc
from exchange_longhorn.bootstrap import BOOTSTRAP_SCRIPT

K=['kubectl','-n',NS]
def remote(pod,code,data=b''):
    return sp.check_output(K+['exec','-i',pod,'--','python3','-IB','-c',code],input=data,timeout=55)

def send(pod,path,content):
    remote(pod, f'import os,sys;os.umask(0o077);open("{path}","wb").write(sys.stdin.buffer.read())',content)

def stop(p):
    p.terminate()
    p.wait(timeout=15)

def release(n,uid):
    check(get('pod',n)['metadata']['uid']==uid,'trial pod replaced')
    k('delete','pod',n,'--timeout=60s')

def child(stack,r,role):
    old=get('pod',r['name']+'-'+role)
    spec=old['spec']
    check(old['metadata']['labels']['lab.example/trial']==r['name'][:-2] and
          spec['volumes'][0]['persistentVolumeClaim']['claimName']==r['name'] and
          get('pvc',r['name'])['spec']['volumeName']==r['handle'],'trial ownership')
    check(spec['containers'][0]['image']==IMAGE and spec['securityContext']['runAsUser']==r['uid'],'trial image/uid')
    name=r['name']+'-'+role+'-'+secrets.token_hex(3)
    spec.pop('nodeName',None)
    spec['containers'][0]['volumeMounts'][0]['subPath']='files'
    if role=='dav':
        spec['containers'][0]['command']=['python3','-IB','-c',"""import os,time,json
while not os.path.isfile('/tmp/go'): time.sleep(.2)
os.execv('/tmp/dav',json.load(open('/tmp/args')))"""]
    pod=dict(apiVersion='v1',kind='Pod',metadata=dict(name=name,labels=old['metadata']['labels']),spec=spec)
    result=json.loads(k('create','-f','-','-o','json',obj=pod))
    if role=='ws':
        r['ws_stack']=stack.enter_context(ExitStack())
        stack=r['ws_stack']
    stack.callback(release,name,result['metadata']['uid'])
    return name

def configure(stack,work,records,binary):
    ca,cert,key=support.make_certs(work)
    for i,r in enumerate(records):
        check(re.fullmatch(r'ex50-[a-f0-9]{10}-'+str(i),r['name']) and r['uid']==31011+i,'trial name')
        old=r['name']+'-ws'
        check(get('pod',old)['metadata']['labels']['lab.example/trial']==old[:-5],'workspace label')
        claim=get('pvc',r['name'])
        check(claim['spec']['volumeName']==r['handle'],'volume mismatch')
        binding=json.loads(nc.FIXTURES.read_text())[i]['binding']
        check(binding['posix_uid']==r['uid'],'bootstrap uid')
        argv=[str(r['uid'])]*2+[binding['storage_id'],r['name'],binding['coder_uuid'],
              claim['metadata']['uid'],r['handle'],str(binding['generation'])]
        command=BOOTSTRAP_SCRIPT.replace('root="/bootstrap"', 'root="/exchange"')
        for _ in range(2):
            boot=json.loads(sp.check_output(K+['exec',old,'--','python3','-IB','-c',command,*argv],timeout=20))
            check(boot['verified'] and boot['files']['uid']==r['uid'] and boot['files']['mode']=='0700'
                  and boot['pvc_uid']==claim['metadata']['uid'] and boot['volume_handle']==r['handle'],'bootstrap')
        print('PASS initialization twice',r['uid'])
        r['ws']=child(stack,r,'ws')
        r['dav']=child(stack,r,'dav')
        r['port']=support.free_port()
        r['url']='https://127.0.0.1:'+str(r['port'])
        wd=work/str(i)
        wd.mkdir()
        r['state']=support.make_state(wd,nc.FIXTURES,str(i+1)*32,test_base=r['url'])
    for i,r in enumerate(records):
        for role in ('ws','dav'):
            k('wait','pod/'+r[role],'--for=condition=Ready','--timeout=90s')
        args=['/tmp/dav','--data-dir=/data','--listen=127.0.0.1:8443','--auth-file=/tmp/auth',
              '--tls-cert=/tmp/crt','--tls-key=/tmp/key','--expected-uid='+str(r['uid']),
              '--expected-fstype=nfs4','--expected-source='+r['handle']]
        def install(pod):
            for p,src in [('dav',binary),('auth',r['state']/'auth.json'),('crt',cert),('key',key)]:
                send(pod,'/tmp/'+p,src.read_bytes())
            remote(pod,"import os;os.chmod('/tmp/dav',0o700)")
        if i==0:
            old=r['name']+'-dav'
            install(old)
            p=sp.run(K+['exec',old,'--','timeout','3',*args],capture_output=True,timeout=10)
            check(p.returncode==1 and b'startup refused' in p.stderr,'volume root not rejected')
            print('PASS root rejected')
            remote(old,"import os;[os.unlink('/tmp/'+n) for n in ('dav','auth','crt','key')]")
        install(r['dav'])
        send(r['dav'],'/tmp/args',json.dumps(args).encode())
        send(r['dav'],'/tmp/go',b'1')
        tunnel=sp.Popen(K+['port-forward','--address=127.0.0.1','pod/'+r['dav'],str(r['port'])+':8443'],
                        stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        stack.callback(stop,tunnel)
        for _ in range(35):
            try:
                if requests.get(r['url']+'/healthz',verify=str(ca),timeout=2).status_code==200:
                    break
            except requests.RequestException:
                pass
            time.sleep(.4)
        else:
            print(k('logs',r['dav'])[-350:])
            raise RuntimeError('DAV health')
        print('PASS real DAV mount',r['uid'])
    return ca

def exercise(stack,work,rows,ca):
    suite=nc.NextcloudExchangeTest()
    suite.ca=ca
    suite.bundle=support.trust_bundle(ca,work/'bundle.crt')
    case=suite._case()
    stack.callback(case.cleanup)
    case.setup()
    for i,r in enumerate(rows):
        r['user']='nc-'+str(i+1)
        r['pw']=secrets.token_urlsafe(18)
        suite._add_user(case,r['user'],r['pw'])
    case.occ("config:system:set","default_certificates_bundle_path","--value",str(suite.bundle))
    case.occ("config:system:set","allow_local_remote_servers","--value","true","--type","boolean")
    case.occ("security:certificates:import",str(ca))
    suite._restart_nextcloud(case)
    occ=suite._occ(case)
    for i,r in enumerate(rows):
        result=support.nc.apply_mount(occ,r['state'])
        check(result['ok'] and result['user']==r['user'],'binding')
        r['path']='/remote.php/dav/files/'+r['user']+'/'+urllib.parse.quote('我的实验文件')+'/'
        r['payload']=secrets.token_bytes(1048591+i)
        send(r['ws'],'/exchange/same.bin',r['payload'])
    for r in rows:
        code,data=case.get(r['user'],r['pw'],r['path']+'same.bin')
        check(code==200 and data==r['payload'],'workspace to Cloud')
        p=work/r['user']
        p.write_bytes(r['payload'][::-1])
        check(case.dav(r['user'],r['pw'],'PUT',r['path']+'cloud.bin',data=p)==201,'Cloud PUT')
        check(remote(r['ws'],"import sys;sys.stdout.buffer.write(open('/exchange/cloud.bin','rb').read())")==p.read_bytes(),'Cloud to workspace')
        print('PASS both directions and same name',r['user'])
    for r in rows:
        send(r['ws'],'/exchange/last.bin',r['payload'][:4096])
        r['ws_stack'].close()
        check(case.get(r['user'],r['pw'],r['path']+'last.bin')==(200,r['payload'][:4096]),'stopped workspace')
        remote(r['dav'],"import os;os.unlink('/data/last.bin')")
        print('PASS Cloud read after workspace pod removal',r['user'])
    for i,r in enumerate(rows):
        support.ctl.revoke_state(r['state'])
        send(r['dav'],'/tmp/auth',(r['state']/'auth.json').read_bytes())
        check(requests.get(r['url']+'/healthz',verify=str(ca),timeout=3).status_code==503,'revocation')
        check(case.get(r['user'],r['pw'],r['path']+'same.bin')[0]!=200,'revoked access')
        if i==0:
            b=rows[1]
            check(case.get(b['user'],b['pw'],b['path']+'same.bin')==(200,b['payload']),'other account')
        check(support.nc.remove_mount(occ,r['state'])['removed'],'remove mount')
    print('PASS revocation and unaffected second account')

if __name__=='__main__':
    rows=json.loads(Path(sys.argv[1]).read_text())
    with ExitStack() as stack:
        work=Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/dev/shm')))
        ca=configure(stack,work,rows,Path(sys.argv[2]))
        exercise(stack,work,rows,ca)
