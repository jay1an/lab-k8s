"""Live admission only in a new synthetic namespace. All publisher requests use server dry-run."""
import base64
import json
import re
import secrets
import subprocess as sp
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import yaml

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_lifecycle import BINDING, ROW, ROOT, IMAGE, contract, check

tag='exad-'+secrets.token_hex(6)
owner=str(uuid.uuid4())
target='coder-u-'+owner
label={'lab.example/trial':tag}
sid=BINDING['storage_id']
rbac='rbac.authorization.k8s.io/v1'
pilot=ROOT/'deploy/lab-runtime/r50-exchange-pilot'
davpath=ROOT/'deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml'


def kub(*cmd,data=None):
    return sp.check_output(['kubectl',*cmd],input=data,timeout=150)


def cleanup(kind,name,uid):
    raw=kub('get',kind,name,'-o','json')
    meta=json.loads(raw)['metadata']
    check(meta['uid']==uid and meta['labels']['lab.example/trial']==tag,'cleanup identity')
    kub('delete',kind,name,'--timeout=110s')


def add(stack,kind,name,api='v1',ns=None,labels=None,**fields):
    meta=dict(name=name,labels={**(labels or {}),**label})
    if ns:
        check(ns in (tag,target),'outside trial')
        meta['namespace']=ns
    obj=dict(apiVersion=api,kind=kind,metadata=meta,**fields)
    result=json.loads(kub('create','-f','-','-o','json',data=json.dumps(obj).encode()))
    if not ns:
        stack.callback(cleanup,kind,name,result['metadata']['uid'])
    return result


def roles(stack):
    add(stack,'ServiceAccount','hook',ns=tag)
    add(stack,'ClusterRole',tag,rbac,rules=[dict(apiGroups=[''],resources=['namespaces'],
                                               resourceNames=[target],verbs=['get'])])
    add(stack,'ClusterRoleBinding',tag,rbac,
        subjects=[dict(kind='ServiceAccount',name='hook',namespace=tag)],
        roleRef=dict(kind='ClusterRole',name=tag,apiGroup=rbac.split('/')[0]))
    for account in ['exchange','exchange-dav']:
        add(stack,'ServiceAccount',account,ns=tag,automountServiceAccountToken=False)
    for obj in yaml.safe_load_all((pilot/'rbac.yaml').read_text()):
        kind=obj.pop('kind')
        name=obj.pop('metadata')['name']
        check(obj.pop('apiVersion')==rbac and kind in ('Role','RoleBinding'),'trial role')
        if kind=='RoleBinding':
            check(len(obj['subjects'])==1 and obj['subjects'][0]['kind']=='ServiceAccount','subject')
            obj['subjects'][0]['namespace']=tag
        add(stack,kind,name,rbac,ns=target,**obj)


def runtime(stack,work,binary,boot,dav):
    name='admission'
    service=name+'.'+tag+'.svc'
    cert,key=work/'cert',work/'key'
    sp.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-subj','/CN='+service,'-addext','subjectAltName=DNS:'+service,
            '-addext','basicConstraints=critical,CA:TRUE','-keyout',str(key),'-out',str(cert)],
           check=True,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    args=['/run/trial/runtime','--mode=admission','--listen=:9443','--namespace='+tag,'--service-account=hook',
          '--policy-url=http://127.0.0.1:1','--policy-token-file=/run/trial/token',
          '--tls-cert=/run/trial/cert','--tls-key=/run/trial/key',
          '--exchange-publisher-namespace='+tag,'--exchange-publisher-service-account=exchange',
          '--exchange-dav-publisher-namespace='+tag,'--exchange-dav-publisher-service-account=exchange-dav',
          '--exchange-bootstrap-image='+boot,'--exchange-dav-image='+dav]
    ports=[dict(port=9443,protocol='TCP')]
    add(stack,'NetworkPolicy','hook',api='networking.k8s.io/v1',ns=tag,
        spec=dict(podSelector={},policyTypes=['Ingress','Egress'],
          ingress=[{'from':[{'ipBlock':{'cidr':ip}} for ip in ('192.168.1.205/32','172.20.242.0/26')],'ports':ports}],
          egress=[{'to':[{'ipBlock':{'cidr':'192.168.1.205/32'}}],'ports':[dict(port=6443,protocol='TCP')]},
                  {'to':[{'ipBlock':{'cidr':'172.21.0.1/32'}}],'ports':[dict(port=443,protocol='TCP')]}]))
    add(stack,'Service',name,ns=tag,spec=dict(selector=label,ports=[dict(port=443,targetPort=9443)]))
    launcher="""import os,time,json
while not os.path.isfile('/run/trial/start'):time.sleep(.2)
os.execv('/run/trial/runtime',json.load(open('/run/trial/args')))"""
    add(stack,'Pod',name,ns=tag,spec=dict(serviceAccountName='hook',restartPolicy='Never',
        activeDeadlineSeconds=600,terminationGracePeriodSeconds=2,nodeSelector={'lab.example/role':'compute'},
        securityContext=dict(runAsNonRoot=True,runAsUser=10000,runAsGroup=10000,fsGroup=10000,
                             seccompProfile=dict(type='RuntimeDefault')),
        containers=[dict(name=name,image=IMAGE,imagePullPolicy='Never',command=['python3','-IB','-c',launcher],
           securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,capabilities=dict(drop=['ALL'])),
           volumeMounts=[dict(name='tmp',mountPath='/run/trial')])],
        volumes=[dict(name='tmp',emptyDir=dict(medium='Memory',sizeLimit='40Mi'))]))
    kub('-n',tag,'wait','pod/'+name,'--for=condition=Ready','--timeout=80s')
    for file,data in [('runtime',binary.read_bytes()),('cert',cert.read_bytes()),('key',key.read_bytes()),
                      ('token',secrets.token_bytes(32).hex().encode()),('args',json.dumps(args).encode()),('start',b'1')]:
        kub('-n',tag,'exec','-i',name,'--','python3','-IB','-c',
            "import os,sys;os.umask(0o077);p='/run/trial/'+sys.argv[1];open(p,'xb').write(sys.stdin.buffer.read());os.chmod(p,0o700)",
            file,data=data)
    time.sleep(2)
    check(json.loads(kub('-n',tag,'get','pod',name,'-o','json'))['status']['phase']=='Running','hook stopped')
    return dict(service=dict(namespace=tag,name=name,port=443,path='/validate'),
                caBundle=base64.b64encode(cert.read_bytes()).decode())


def request(obj,account,deny=None):
    obj['metadata']['namespace']=target
    result=sp.run(['kubectl','-n',target,'--as','system:serviceaccount:'+tag+':'+account,
                   'create','--dry-run=server','-f','-','-o','name'],input=json.dumps(obj).encode(),
                  capture_output=True,timeout=30)
    err=result.stderr.decode()
    if deny:
        check(result.returncode!=0 and tag+'.lab.example' in err and deny in err,
              'expected explicit webhook refusal: '+err[:350])
    else:
        check(result.returncode==0,'expected admission: '+err[:350])
    print('PASS',obj['kind'],account,'denied by hook' if deny else 'admitted (dry-run)')


def main(binary,boot,dav):
    for img in [boot,dav]:
        check(re.fullmatch(r'lab\.local/lab-exchange-(bootstrap|dav)@sha256:[a-f0-9]{64}',img),'image')
    print('Temporary namespaces',tag,target)
    with ExitStack() as stack:
        work=Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/dev/shm')))
        restricted={'pod-security.kubernetes.io/enforce':'restricted'}
        add(stack,'Namespace',tag,labels=restricted)
        add(stack,'Namespace',target,labels=restricted)
        add(stack,'NetworkPolicy','deny',api='networking.k8s.io/v1',ns=target,
            spec=dict(podSelector={},policyTypes=['Ingress','Egress']))
        roles(stack)
        cfg=runtime(stack,work,binary,boot,dav)
        patch=dict(metadata=dict(labels={'lab.example/managed-by':'lab-runtime','lab.example/owner-id':owner},
            annotations={'lab.example/exchange-'+k:v for k,v in {
                'storage-id':sid,'claim':'exchange-'+sid,'phase':'pending','generation':'1','uid':'31011'}.items()}))
        kub('patch','ns',target,'--type=merge','-p',json.dumps(patch))
        selector=dict(matchLabels={**label,'kubernetes.io/metadata.name':target})
        hook=dict(name=tag+'.lab.example',sideEffects='None',failurePolicy='Fail',timeoutSeconds=5,
             admissionReviewVersions=['v1'],clientConfig=cfg,namespaceSelector=selector,
             rules=[dict(apiGroups=[g],apiVersions=['v1'],operations=['CREATE'],resources=res,scope='Namespaced')
                    for g,res in [('', ['persistentvolumeclaims','pods']),('apps',['deployments'])]])
        add(stack,'ValidatingWebhookConfiguration',tag,api='admissionregistration.k8s.io/v1',webhooks=[hook])
        time.sleep(4)
        claim=contract['pending_pvc'](ROW,True)
        claim['metadata']['labels']['lab.example/owner-id']=owner
        claim['metadata']['annotations']['lab.example/generation']='2'
        request(claim,'exchange','generation')
        claim['metadata']['annotations']['lab.example/generation']='1'
        request(claim,'exchange')
        deployment=yaml.safe_load(davpath.read_text())
        deployment['spec']['template']['spec']['containers'][0]['image']=dav
        request(deployment,'exchange-dav','not ready')
        patch['metadata']['annotations'].update({'lab.example/exchange-phase':'ready',
                'lab.example/exchange-pvc-uid':'00000000-0000-0000-0000-000000000065',
                'lab.example/exchange-volume-handle':'pvc-00000000-0000-0000-0000-000000000065'})
        kub('patch','ns',target,'--type=merge','-p',json.dumps(patch))
        time.sleep(6)
        request(deployment,'exchange-dav')
        deployment['metadata']['name']='ordinary'
        template=deployment['spec']['template']
        template['metadata']['labels']['app']='ordinary'
        deployment['spec']['selector']['matchLabels']['app']='ordinary'
        request(deployment,'exchange-dav','DAV publisher may only')
        request(dict(apiVersion='v1',kind='Pod',metadata=dict(name='ordinary'),spec=template['spec']),
                'exchange','bootstrap publisher may only')
    print('PASS trial released')


if __name__=='__main__':
    main(Path(sys.argv[1]),'lab.local/lab-exchange-bootstrap@'+Path(sys.argv[2]).read_text().strip(),
         'lab.local/lab-exchange-dav@'+Path(sys.argv[3]).read_text().strip())
