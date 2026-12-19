"""R50: isolated Cloud PHP -> ClusterIP -> synthetic DAV. No production mounts."""
import json
import re
import secrets
import subprocess as sp
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exchange_trial_web import NS, check, child, get, k, nc, remote, send, support

CLOUD = 'lab-cloud'
IMAGE = 'localhost/lab-cloud-app:401a8e736e0dd1b492bd803a'


def call(ns, *args, payload=None):
    return sp.check_output(['kubectl', '-n', ns, *args], text=True, input=payload, timeout=100)


def release(ns, kind, name, uid):
    check(call(ns, 'get', kind, name, '-o', 'jsonpath={.metadata.uid}') == uid, 'object replaced')
    call(ns, 'delete', kind, name, '--timeout=80s')


def create(stack, ns, kind, name, spec):
    api = 'networking.k8s.io/v1' if kind == 'NetworkPolicy' else 'v1'
    obj = dict(apiVersion=api, kind=kind, metadata=dict(name=name, labels={'app':name}), spec=spec)
    out = json.loads(call(ns,'create','-f','-','-o','json',payload=json.dumps(obj)))
    stack.callback(release, ns, kind, name, out['metadata']['uid'])
    return out


def peer(ns, labels):
    return dict(namespaceSelector={'matchLabels':{'kubernetes.io/metadata.name':ns}},
                podSelector={'matchLabels':labels})


def client_spec():
    return dict(automountServiceAccountToken=False,enableServiceLinks=False,restartPolicy='Never',
              activeDeadlineSeconds=300,terminationGracePeriodSeconds=1,
              nodeSelector={'kubernetes.io/hostname':'lab-control-02'},
              tolerations=[dict(key='node.kubernetes.io/unschedulable',operator='Exists',effect='NoSchedule'),
                           dict(key='lab.example/reserved',value='pending',operator='Equal',effect='NoSchedule')],
              securityContext=dict(runAsNonRoot=True,runAsUser=99,runAsGroup=99,seccompProfile={'type':'RuntimeDefault'}),
              containers=[dict(name='probe',image=IMAGE,imagePullPolicy='Never',command=['php','-r','sleep(290);'],
                               securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                                                    capabilities={'drop':['ALL']}),
                               volumeMounts=[dict(name='tmp',mountPath='/tmp')])],
              volumes=[dict(name='tmp',emptyDir=dict(medium='Memory',sizeLimit='8Mi'))])


def trial(stack, work, row, binary):
    check(re.fullmatch(r'ex50-[a-f0-9]{10}-0',row['name']) and row['uid']==31011,'trial only')
    check(get('pvc',row['name'])['spec']['volumeName']==row['handle'],'trial claim')
    for ns, policy in [(NS,'isolate-trial'),(CLOUD,'deny-default')]:
        spec=json.loads(call(ns,'get','netpol',policy,'-o','json'))['spec']
        check(spec==dict(podSelector={},policyTypes=['Ingress','Egress']),'expected default deny')
    old=row['name']+'-ws'
    check(get('pod',old)['metadata']['labels']['lab.example/trial']==row['name'][:-2],'trial label')
    remote(old,"import os,stat; p='/exchange/files'; os.makedirs(p,0o700,exist_ok=True); s=os.lstat(p); assert stat.S_ISDIR(s.st_mode) and s.st_uid==31011 and stat.S_IMODE(s.st_mode)==0o700")
    dav=child(stack,row,'dav')
    k('wait','pod/'+dav,'--for=condition=Ready','--timeout=90s')
    name='exnet-'+secrets.token_hex(6)
    k('label','pod',dav,'lab.example/r50-net='+name)
    labels={'lab.example/r50-net':name}
    client={'app':name}
    host=name+'.'+NS+'.svc'
    ports=[dict(protocol='TCP',port=8443)]
    service=create(stack,NS,'Service',name,dict(selector=labels,ports=ports))
    ip=service['spec']['clusterIP']
    create(stack,NS,'NetworkPolicy',name,dict(podSelector={'matchLabels':labels},policyTypes=['Ingress'],
            ingress=[{'from':[peer(CLOUD,client)],'ports':ports}]))
    ca,cert,key=support.make_certs(work)
    ext=work/'ext'
    ext.write_text('subjectAltName=DNS:'+host+'\n')
    sp.run(['openssl','x509','-req','-in',str(work/'server.csr'),'-CA',str(ca),'-CAkey',str(work/'ca.key'),
            '-CAcreateserial','-out',str(cert),'-days','1','-extfile',str(ext)],check=True,stderr=sp.DEVNULL)
    state=support.make_state(work,nc.FIXTURES,'1'*32,test_base='https://127.0.0.1:8443')
    for p,src in [('dav',binary),('auth',state/'auth.json'),('crt',cert),('key',key)]:
        send(dav,'/tmp/'+p,src.read_bytes())
    remote(dav,"import os;os.chmod('/tmp/dav',0o700)")
    args=['/tmp/dav','--data-dir=/data','--listen=:8443','--auth-file=/tmp/auth','--tls-cert=/tmp/crt',
          '--tls-key=/tmp/key','--expected-uid=31011','--expected-fstype=nfs4','--expected-source='+row['handle']]
    send(dav,'/tmp/args',json.dumps(args).encode())
    send(dav,'/tmp/go',b'1')
    spec=client_spec()
    create(stack,CLOUD,'Pod',name,spec)
    call(CLOUD,'wait','pod/'+name,'--for=condition=Ready','--timeout=90s')
    call(CLOUD,'exec','-i',name,'--','php','-r',"file_put_contents('/tmp/ca',stream_get_contents(STDIN));",
         payload=ca.read_text())
    def probe(trust=True, pinned=False):
        code="""
        $c=curl_init('https://' . HOST . ':8443/healthz');
        curl_setopt_array($c,[CURLOPT_PROXY=>'',CURLOPT_CONNECTTIMEOUT=>3,CURLOPT_TIMEOUT=>5,
          CURLOPT_RETURNTRANSFER=>true,CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2]);
        if(TRUST)curl_setopt($c,CURLOPT_CAINFO,'/tmp/ca');
        if(PIN)curl_setopt($c,CURLOPT_RESOLVE,[HOST.':8443:'.IP]);
        curl_exec($c);echo json_encode([curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE)]);
        """.replace('TRUST',json.dumps(trust)).replace('PIN',json.dumps(pinned))
        return json.loads(call(CLOUD,'exec',name,'--','php','-r',
            "define('HOST','"+host+"');define('IP','"+ip+"');"+code))
    blocked=probe(pinned=True)
    check(blocked[0] in (7,28),'default denial expected')
    create(stack,CLOUD,'NetworkPolicy',name,dict(podSelector={'matchLabels':client},policyTypes=['Egress'],
           egress=[{'to':[peer(NS,labels)],'ports':ports}]))
    time.sleep(2)
    direct=probe(pinned=True)
    dns=probe()
    print('Default deny, pinned TLS, no DNS rule:',blocked,direct,dns)
    check(direct==[0,200] and dns[0] in (6,28),'pinned TLS or DNS isolation')
    create(stack,CLOUD,'NetworkPolicy',name+'-dns',dict(podSelector={'matchLabels':client},policyTypes=['Egress'],
           egress=[{'to':[peer('kube-system',{'k8s-app':'kube-dns'})],
                    'ports':[dict(port=53,protocol=p) for p in ('UDP','TCP')]}]))
    time.sleep(2)
    untrusted=probe(False)
    trusted=probe()
    print('Service DNS, untrusted and trusted TLS:',untrusted,trusted)
    check(untrusted[0]==60 and trusted==[0,200],'TLS verification')
    print('PASS lab-control-02 PHP to DAV, scoped DNS, TLS and ClusterIP')


if __name__=='__main__':
    with ExitStack() as stack:
        work=Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/dev/shm')))
        trial(stack,work,json.loads(Path(sys.argv[1]).read_text())[0],Path(sys.argv[2]))
