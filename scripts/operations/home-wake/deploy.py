"""Render a restricted watcher for the three verified Home PVs only."""
import json,subprocess,hashlib
from pathlib import Path
def read(*args):
    return subprocess.check_output(['kubectl',*args],text=True).strip()
if read('config','current-context')!='kubernetes-admin@lab-gpu-cloud':
    raise SystemExit('wrong context')
volumes=[]
for uid in ('5453e237-fd55-41db-9610-4eb255ae3283','ad3c6499-6743-4726-b209-836922715c87','0a985f29-705f-46bb-bf6d-caf0e8915d62'):
    ns='coder-u-'+uid
    claim='home-'+uid.replace('-','')
    pvc=json.loads(read('-n',ns,'get','pvc',claim,'-o','json'))
    vol=pvc['spec']['volumeName']
    pv=json.loads(read('get','pv',vol,'-o','json'))['spec']
    if not (pv['claimRef']['uid']==pvc['metadata']['uid'] and pv['storageClassName']=='lab-home-longhorn'
            and pv['csi']['driver']=='driver.longhorn.io' and pv['csi']['volumeHandle']==vol
            and vol=='pvc-'+pvc['metadata']['uid'] and pvc['status']['phase']=='Bound'):
        raise SystemExit('Home drift')
    volumes.append(vol)
name='lab-home-wake'
code=Path(__file__).with_name('wake.py').read_text()
objs=[]
def add(kind,api='v1',namespace=name,**kw):
    meta={'name':name}
    if namespace:
        meta['namespace']=namespace
    objs.append(dict(apiVersion=api,kind=kind,metadata=meta,**kw))
add('Namespace',namespace=None)
objs[-1]['metadata']['labels']={'pod-security.kubernetes.io/enforce':'restricted'}
add('ServiceAccount')
add('ConfigMap',data={'wake.py':code})
rbac='rbac.authorization.k8s.io'
add('Role',rbac+'/v1','longhorn-system',rules=[
    dict(apiGroups=['longhorn.io'],resources=[resource],resourceNames=volumes,verbs=verbs)
    for resource,verbs in [('volumeattachments',['list','watch']),('sharemanagers',['get','patch'])]])
add('RoleBinding',rbac+'/v1','longhorn-system',subjects=[dict(kind='ServiceAccount',namespace=name,name=name)],
    roleRef=dict(apiGroup=rbac,kind='Role',name=name))
labels={"app":name}
add('NetworkPolicy','networking.k8s.io/v1',spec=dict(
    podSelector=dict(matchLabels=labels),policyTypes=['Ingress','Egress'],ingress=[],
    egress=[dict(to=[dict(ipBlock=dict(cidr=ip+'/32'))],ports=[dict(protocol='TCP',port=port)])
            for ip,port in [('172.21.0.1',443),('192.168.1.205',6443)]]))
pod=dict(serviceAccountName=name,nodeSelector={'kubernetes.io/hostname':'lab-control-02'},
    tolerations=[dict(key='node.kubernetes.io/unschedulable',operator='Exists',effect='NoSchedule'),
                 dict(key='lab.example/reserved',value='pending',effect='NoSchedule')],
    securityContext=dict(runAsNonRoot=True,runAsUser=65532,runAsGroup=65532,seccompProfile=dict(type='RuntimeDefault')),
    volumes=[dict(name='script',configMap=dict(name=name))],
    containers=[dict(name='watch',image='localhost/lab-cloud-app:401a8e736e0dd1b492bd803a',imagePullPolicy='Never',
        command=['/usr/bin/python3','-IBu','/script/wake.py'],workingDir='/',
        env=[dict(name='HOME_VOLUMES',value=','.join(volumes))],
        securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,capabilities=dict(drop=['ALL'])),
        volumeMounts=[dict(name='script',mountPath='/script',readOnly=True)],
        resources=dict(requests=dict(cpu='5m',memory='32Mi'),limits=dict(cpu='150m',memory='96Mi')))])
add('Deployment','apps/v1',spec=dict(replicas=1,strategy=dict(type='Recreate'),selector=dict(matchLabels=labels),
    template=dict(metadata=dict(labels=labels,annotations={'lab.example/revision':hashlib.sha256(code.encode()).hexdigest()}),spec=pod)))
print(json.dumps(dict(apiVersion='v1',kind='List',items=objs)))
