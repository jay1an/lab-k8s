"""Deploy an internal-only PEP 503 cache using the pinned offline CPU runtime."""
import hashlib,json,os,subprocess as sp,sys,tempfile
from pathlib import Path
import yaml
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cert import issue
root=Path(__file__).resolve().parents[3]
src=root/'deploy/workspace-egress/python-index'
ns='lab-python-index'
host=ns+'.'+ns+'.svc.cluster.local'
state=root/'target/r54'
os.umask(0o077)
state.mkdir(exist_ok=True)
def k(*args,data=None):
    return sp.check_output(['kubectl',*args],input=data,text=True,timeout=180).strip()
def apply(o):
    print(k('apply','-f','-',data=json.dumps(o)))
def deploy():
    namespace,sa,pvc,dep,svc=yaml.safe_load_all((src/'manifests.yaml').read_text())
    apply(namespace)
    for obj in yaml.safe_load_all((src/'networkpolicies.yaml').read_text()):apply(obj)
    secret,cert=issue(k,ns,host)
    (state/'index.crt').write_bytes(cert)
    code=(src/'service.py').read_text()
    name='index-'+hashlib.sha256(code.encode()).hexdigest()[:16]
    apply(dict(apiVersion='v1',kind='ConfigMap',metadata=dict(name=name,namespace=ns),immutable=True,data={'service.py':code}))
    spec=dep['spec']['template']['spec']
    next(v for v in spec['volumes'] if v['name']=='tls')['secret']['secretName']=secret
    spec['nodeSelector']={'lab.example/role':'compute'}
    c=spec['containers'][0]
    c.update(image='lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737',imagePullPolicy='Never',command=['/usr/bin/python3','-IBu','/app/service.py'],workingDir='/tmp')
    c['volumeMounts'].append(dict(name='code',mountPath='/app',readOnly=True))
    spec['volumes'].append(dict(name='code',configMap=dict(name=name)))
    for e in c['env']:
        if e['name']=='LAB_PYPI_CAPACITY_BYTES':e['value']=str(16*1024**3)
    for o in sa,pvc,svc,dep:apply(o)
    print(k('-n',ns,'rollout','status','deployment/'+ns,'--timeout=150s'))
if __name__=='__main__':
    if k('config','current-context')!='kubernetes-admin@lab-gpu-cloud' or sys.argv[1:]!=['--apply']:raise SystemExit('check context or mode')
    deploy()
