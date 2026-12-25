"""Install verified training resources. Workspaces and students get no Kubernetes permissions."""
import hashlib
import json
import sys
from pathlib import Path

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent))
from release_bundle import k,require

tag='lab-training-r58'
rbac='rbac.authorization.k8s.io/v1'


def objects(user):
    ns='coder-u-'+user
    def item(api,kind,name,namespace=None,**fields):
        meta=dict(name=name,labels={'app.kubernetes.io/managed-by':'lab-training','lab.example/component':'training'})
        if namespace:
            meta['namespace']=namespace
        return dict(apiVersion=api,kind=kind,metadata=meta,**fields)
    ca=(here.parents[2]/'target/r54/index.crt').read_bytes()
    require(hashlib.sha256(ca).hexdigest()=='83e417b355d42d7ab48d6cc33582bf7ba2af0b65ec3ac2fc73d313188cce80d4'
        and ca.count(b'BEGIN CERTIFICATE')==1 and b'PRIVATE' not in ca,'package CA changed')
    yield item('scheduling.k8s.io/v1','PriorityClass','lab-batch',globalDefault=False,value=-10,preemptionPolicy='Never')
    yield item('v1','ConfigMap','lab-training-index-83e417b355d4',ns,immutable=True,data={'ca.crt':ca.decode()})
    tasks={'app':'lab-training','lab.example/managed-by':'lab-runtime','lab.example/owner-id':user,
           'lab.example/training-phase':'prepare'}
    def peer(name,pods):
        return dict(namespaceSelector=dict(matchLabels={'kubernetes.io/metadata.name':name}),
                    podSelector=dict(matchLabels=pods))
    ports=[dict(protocol='TCP',port=8443)]
    index={'app':'lab-python-index'}
    yield item('networking.k8s.io/v1','NetworkPolicy',tag,ns,
        spec=dict(podSelector=dict(matchLabels=tasks),policyTypes=['Egress'],egress=[
            dict(to=[peer('kube-system',{'k8s-app':'kube-dns'})],ports=[dict(protocol=t,port=53) for t in ('UDP','TCP')]),
            dict(to=[peer('lab-python-index',index)],ports=ports)]))
    yield item('networking.k8s.io/v1','NetworkPolicy',tag+'-'+user,'lab-python-index',
        spec=dict(podSelector=dict(matchLabels=index),policyTypes=['Ingress'],ingress=[
             {'from':[peer(ns,tasks)],'ports':ports}]))
    yield item(rbac,'Role',tag,ns,rules=[
        dict(apiGroups=['batch'],resources=['jobs'],verbs=['create','patch','delete']),
        dict(apiGroups=[''],resources=['pods/log'],verbs=['get'])])
    yield item(rbac,'RoleBinding',tag,ns,
        roleRef=dict(apiGroup='rbac.authorization.k8s.io',kind='Role',name=tag),
        subjects=[dict(kind='ServiceAccount',name='lab-runtime',namespace='lab-runtime-system')])


def install(user,dry,verify=False):
    ns='coder-u-'+user
    labels=json.loads(k('get','namespace',ns,'-o','json'))['metadata']['labels']
    require(labels['lab.example/owner-id']==user and labels['lab.example/managed-by']=='lab-runtime'
        and labels.get('lab.example/suspended')!='true' and labels['pod-security.kubernetes.io/enforce']=='restricted','scope changed')
    deny=json.loads(k('-n',ns,'get','netpol','lab-runtime-default-deny','-o','json'))['spec']
    require(not deny['podSelector'] and set(deny['policyTypes'])=={'Ingress','Egress'} and not deny.get('ingress')
            and not deny.get('egress'),'network isolation missing')
    for item in objects(user):
        meta=item['metadata']
        scope=['-n',meta['namespace']] if 'namespace' in meta else []
        current=k(*scope,'get',item['kind'],meta['name'],'--ignore-not-found','-o','json')
        if not current:
            require(not verify,"missing "+item["kind"])
            current=k('create','--dry-run='+('server' if dry else 'none'),'-f','-','-o','json',obj=item)
        got=json.loads(current)
        if item['kind']=='PriorityClass':
            got.setdefault('globalDefault',False)
        require(all(got.get(key)==value for key,value in item.items() if key!='metadata') and
                all(got['metadata'][key]==value for key,value in meta.items()),'object drift '+item['kind'])
        print('PASS',item['kind'],meta['name'],'dry run' if dry else 'enrolled')


if __name__=='__main__':
    sys.path.insert(0,str(here))
    from services import owner
    require(sys.argv[1:] in (['--check'],['--apply']),'use --check or --apply')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    install(owner,True)
    if sys.argv[1]=='--apply':
        install(owner,False)
