"""Disposable real-image exchange QA. No production claims, accounts or mounts."""
import copy
import hashlib
from contextlib import ExitStack

import json
import secrets
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exchange_lifecycle as life
import exchange_cache as cache
import exchange_trial_network as net
from exchange_trial_web import nc, support
from exchange_lifecycle import NS, check, cmd, create, get, remove


def deploy(work, claim, pv, rotatable=False):
    ca, cert, key = support.make_certs(work)
    rows = json.loads(Path(nc.FIXTURES).read_text())
    for phase in ('ready', 'revoked'):
        rows[0][phase]['exchange'].update(pvc_uid=claim['uid'], volume_handle=pv)
    fixture = work/'bound.json'
    fixture.write_text(json.dumps(rows))
    state = support.make_state(work, fixture, life.BINDING['storage_id'],
                               test_base='https://127.0.0.1:8443')
    ext = work/'ext'
    ext.write_text('subjectAltName=IP:127.0.0.1,DNS:'+NS+'-probe.'+NS+'.svc\n')
    sp.run(['openssl','x509','-req','-in',str(work/'server.csr'),'-CA',str(ca),'-CAkey',str(work/'ca.key'),
            '-CAcreateserial','-out',str(cert),'-days','1','-extfile',str(ext)],check=True,stderr=sp.DEVNULL)
    obj = yaml.safe_load(cache.t.davpath.read_text())
    obj['metadata']['namespace'] = NS
    spec = obj['spec']['template']['spec']
    c = spec['containers'][0]
    c.update(image=cache.DAV, imagePullPolicy='Never')
    check(c['args'][-1].startswith('--expected-source='), 'source')
    c['args'][-1] = '--expected-source=' + pv
    vol, auth, tls = spec['volumes']
    check(vol['persistentVolumeClaim']['claimName'] == claim['name'], 'claim')
    for v, files in [(auth, {'auth.json':state/'auth.json'}), (tls, {'tls.crt':cert,'tls.key':key})]:
        secret = dict(apiVersion='v1',kind='Secret',immutable=not (rotatable and v is auth),
                      metadata=dict(name=v['secret']['secretName'],namespace=NS),
                      stringData={k:p.read_text() for k,p in files.items()})
        result = sp.run(['kubectl','-n',NS,'create','-f','-'], input=json.dumps(secret).encode(),
                        capture_output=True,timeout=25)
        check(result.returncode == 0, 'temporary secret')
    rb = list(yaml.safe_load_all((cache.t.pilot/'rbac.yaml').read_text()))[-1]
    rb['metadata']['namespace'] = rb['subjects'][0]['namespace'] = NS
    binding = create(rb)['metadata']
    try:
        cmd('--as',life.SA+'-dav','create','-f','-',data=json.dumps(obj).encode())
    finally:
        remove('rolebinding',binding['name'],binding['uid'])
    life.can('create','deployments.apps',False,life.SA+'-dav')
    for _ in range(60):
        pods = json.loads(cmd('get','pods','-l','app=lab-exchange-dav','-o','json'))['items']
        if len(pods)==1:
            pod = pods[0]
            status = pod['status'].get('containerStatuses',[{}])[0]
            if status.get('ready'):
                print('PASS DAV ready, publisher revoked',pod['spec']['nodeName'])
                return pod, support.Service(work,state,work/'unused',ca,cert,key)
            if status.get('restartCount',0)>0:
                raise RuntimeError(cmd('logs',pod['metadata']['name'],'--previous').decode()[:350])
        time.sleep(2)
    raise RuntimeError('DAV readiness timeout')


def cloud_probe(stack, service, expected_digest):
    name = NS+'-probe'
    labels = {'app':'lab-exchange-dav','lab.example/storage-id':life.BINDING['storage_id']}
    client = {'app':name}
    ports = [dict(protocol='TCP',port=8443)]
    host = name+'.'+NS+'.svc'
    check(json.loads(net.call(net.CLOUD,'get','netpol','deny-default','-o','json'))['spec']
          ==dict(podSelector={},policyTypes=['Ingress','Egress']),'cloud default deny')
    net.create(stack,NS,'Service',name,dict(selector=labels,ports=ports))
    net.create(stack,NS,'NetworkPolicy',name,dict(podSelector={'matchLabels':labels},policyTypes=['Ingress'],
            ingress=[{'from':[net.peer(net.CLOUD,client)],'ports':ports}]))
    net.create(stack,net.CLOUD,'NetworkPolicy',name,dict(podSelector={'matchLabels':client},policyTypes=['Egress'],
           egress=[{'to':[net.peer(NS,labels)],'ports':ports},
                   {'to':[net.peer('kube-system',{'k8s-app':'kube-dns'})],
                    'ports':[dict(port=53,protocol=p) for p in ('UDP','TCP')]}]))
    net.create(stack,net.CLOUD,'Pod',name,net.client_spec())
    net.call(net.CLOUD,'wait','pod/'+name,'--for=condition=Ready','--timeout=90s')
    data = secrets.token_hex(1024)
    payload = [service.ca.read_text(), 'https://'+host+':8443'+service.prefix+'/',
               service.username, service.password, data]
    code = """
    [$ca,$url,$user,$pass,$data]=json_decode(stream_get_contents(STDIN),true);
    file_put_contents('/tmp/ca',$ca);
    function probe($path,$method,$auth,$data=null){
        $c=curl_init($path);
        curl_setopt_array($c,[CURLOPT_PROXY=>'',CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>12,
            CURLOPT_CAINFO=>'/tmp/ca',CURLOPT_RETURNTRANSFER=>true,CURLOPT_USERPWD=>$auth,
            CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_CUSTOMREQUEST=>$method]);
        if($data!==null)curl_setopt($c,CURLOPT_POSTFIELDS,$data);
        $body=curl_exec($c);
        return [curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE),hash('sha256',$body)];
    }
    $auth=$user.':'.$pass;
    echo json_encode([probe($url.'work.bin','GET',$auth),probe($url.'php.txt','PUT',$auth,$data),
        probe($url.'work.bin','GET',$user.':wrong'),
        probe(str_replace('/nc-1/','/nc-2/',$url).'work.bin','GET',$auth)]);
    """
    check('/nc-1/' in payload[1],'synthetic identity')
    replies=json.loads(net.call(net.CLOUD,'exec','-i',name,'--','php','-r',code,payload=json.dumps(payload)))
    print('Cloud PHP curl and HTTP', [r[:2] for r in replies])
    check([r[:2] for r in replies[:3]]==[[0,200],[0,201],[0,401]]
          and replies[3][0]==0 and replies[3][1] in (401,403,404),'PHP DAV isolation')
    check(replies[0][2]==expected_digest,'PHP GET digest')
    check(life.remote('workspace',"import sys;sys.stdout.buffer.write(open('/exchange/php.txt','rb').read())")
          ==data.encode(),'PHP PUT bytes')
    print('PASS 02 Cloud PHP DNS, TLS, DAV read/write, wrong password and foreign path denied')


def verify(pod, service, claim):
    node = next(n for n in life.nodes if n != pod['spec']['nodeName'])
    uid = life.mount(claim,node,'workspace')
    proc = sp.Popen(['kubectl','-n',NS,'port-forward','--address=127.0.0.1',
                     'pod/'+pod['metadata']['name'],str(service.port)+':8443'],
                    stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    try:
        with requests.Session() as s:
            s.trust_env = False
            s.verify = str(service.ca)
            url = service.base_url
            for _ in range(30):
                check(proc.poll() is None,'forward stopped')
                try:
                    resp = s.get(service.base+'/healthz',timeout=3)
                    check(resp.status_code == 200,'health')
                    break
                except requests.ConnectionError:
                    time.sleep(.25)
            else:
                raise RuntimeError('forward timeout')
            check(s.get(url,timeout=5).status_code == 401,'anonymous')
            s.auth = (service.username,service.password)
            check(s.request('PROPFIND',url,headers={'Depth':'1'},timeout=5).status_code == 207,'DAV list')
            data = secrets.token_bytes(5242893)
            check(s.put(url+'cloud.bin',data=data,timeout=35).status_code == 201,'DAV PUT')
            life.remote('workspace',"""from pathlib import Path
import sys,time
p=Path('/exchange/cloud.bin')
for _ in range(25):
    if p.exists(): break
    time.sleep(1)
assert p.read_bytes()==sys.stdin.buffer.read()
with Path('/exchange/work.bin').open('xb') as f: f.write(p.read_bytes()[::-1])
""",data)
            check(s.get(url+'work.bin',timeout=35).content == data[::-1],'workspace to DAV')
            check(s.get(url+'work.bin',auth=(service.username,'wrong'),timeout=5).status_code == 401,'bad credential')
            print('PASS anonymous and invalid credential denied, PROPFIND and bidirectional bytes',len(data),node)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    with ExitStack() as stack:
        cloud_probe(stack,service,hashlib.sha256(data[::-1]).hexdigest())
    remove('pod','workspace',uid)


def main(exercise=verify, rotatable=False):
    print('Disposable trial',NS)
    namespace=create(dict(apiVersion='v1',kind='Namespace',metadata=dict(name=NS,labels={
        **life.TRIAL,'pod-security.kubernetes.io/enforce':'restricted'})))
    sc = pv = None
    try:
        rb = life.permissions()
        obj = life.contract['storage_class']()
        obj['metadata'] = dict(name=NS,labels=life.TRIAL)
        obj['reclaimPolicy'] = 'Delete'
        sc = create(obj)
        claim,pv = life.provision()
        boot = copy.deepcopy(life.BOOT)
        boot['metadata']['namespace'] = NS
        c = boot['spec']['containers'][0]
        c['image'] = cache.BOOT
        c['args'][5:7] = [claim['uid'],pv]
        meta = create(boot,True)['metadata']
        name = meta['name']
        for _ in range(80):
            phase = get('pod',name)['status']['phase']
            if phase in ('Succeeded','Failed'):
                break
            time.sleep(2)
        evidence = json.loads(cmd('logs',name))
        check(phase=='Succeeded' and evidence['verified'] and evidence['pvc_uid']==claim['uid']
              and evidence['volume_handle']==pv and evidence['files']['mode']=='0700'
              and evidence['files']['uid']==31011, 'bootstrap '+str(evidence.get('error')))
        remove('pod',name,meta['uid'],True)
        remove('rolebinding',rb,get('rolebinding',rb)['metadata']['uid'])
        life.can('create','pods',False)
        print('PASS bootstrap verified 0700 UID 31011 and publisher revoked')
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            pod,service = deploy(Path(tmp),claim,pv,rotatable)
            exercise(pod,service,claim)
    finally:
        try:
            remove('namespace',NS,namespace['metadata']['uid'])
        finally:
            if sc:
                remove('storageclass',NS,sc['metadata']['uid'])
        if pv:
            cmd('wait','--for=delete','pv/'+pv,'--timeout=120s')
        print('Trial resources released')


if __name__=='__main__':
    main()
