"""Pre-bind separate Retain volumes to 02 and verify with disposable unprivileged pods."""
from pathlib import Path
import runpy,subprocess,json,sys
here=Path(__file__).resolve().parent
m=runpy.run_path(str(here/'move.py'))
b=runpy.run_path(str(here.parent/'platform-backup/backup.py'))
k,get,require=m['k'],m['get'],b['require']
ns='lab-candidate-r8'
coder='lab-coder-official'
claims=[
    (ns,'candidate-pg-data','/var/lib/lab-platform-02/postgres','20Gi','ReadWriteOnce'),
    (ns,'candidate-pg-backups','/data/lab-platform-02/postgres-backups','50Gi','ReadWriteOnce'),
    (coder,'lab-platform-runtime','/var/lib/lab-platform-02/runtime-pack','2Gi','ReadOnlyMany')]
def ensure_volumes():
    for namespace,old,path,size,mode in claims:
        name=old+'-02'
        pv={'apiVersion':'v1','kind':'PersistentVolume','metadata':{'name':name},
            'spec':{'capacity':{'storage':size},'accessModes':[mode],'storageClassName':'',
                    'persistentVolumeReclaimPolicy':'Retain','volumeMode':'Filesystem',
                    'local':{'path':path},'claimRef':{'namespace':namespace,'name':name},
                    'nodeAffinity':{'required':{'nodeSelectorTerms':[{'matchExpressions':[
                        {'key':'kubernetes.io/hostname','operator':'In','values':[m['new']]}]}]}}}}
        pvc={'apiVersion':'v1','kind':'PersistentVolumeClaim','metadata':{'name':name,'namespace':namespace},
             'spec':{'accessModes':[mode],'storageClassName':'','volumeMode':'Filesystem','volumeName':name,
                     'resources':{'requests':{'storage':size}}}}
        for kind,obj in [('pv',pv),('pvc',pvc)]:
            if not k(namespace,'get',kind,name,'--ignore-not-found','-o','name'):
                k(namespace,'create','-f','-',stdin=json.dumps(obj))
            state=get(namespace,kind,name)['spec']
            for field,value in obj['spec'].items():
                if field=='claimRef':
                    require(all(state[field][f]==v for f,v in value.items()),'claim drift')
                else:
                    require(state.get(field,'' if field=='storageClassName' else None)==value,'volume differs '+field)
        k(namespace,'wait','--for=jsonpath={.status.phase}=Bound','pvc/'+name,'--timeout=35s')
        print('PASS bound',name,flush=True)


def holder(node,role):
    source=node==m['old']
    name='platform-vol-'+role
    volumes=[]
    mounts=[]
    for namespace,claim,path,size,mode in claims:
        if role=='runtime' and namespace!=coder or role!='runtime' and namespace==coder:
            continue
        if source and 'backups' in claim:
            continue
        vol='runtime' if namespace==coder else 'backups' if 'backups' in claim else 'pg'
        volumes.append({'name':vol,'persistentVolumeClaim':{'claimName':claim+('' if source else '-02'),
                       'readOnly':source or vol=='runtime'}})
        mounts.append({'name':vol,'mountPath':'/vol/'+vol,'readOnly':source or vol=='runtime'})
    namespace=coder if role=='runtime' else ns
    labels={'lab.example/private-volume-probe':name}
    pod={'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'labels':labels},
         'spec':{**m['placement'](node),'volumes':volumes,'automountServiceAccountToken':False,
         'enableServiceLinks':False,'activeDeadlineSeconds':600,'terminationGracePeriodSeconds':1,
         'securityContext':{'runAsNonRoot':True,'runAsUser':999,'runAsGroup':999,'seccompProfile':{'type':'RuntimeDefault'}},
         'restartPolicy':'Never','containers':[{'name':'check','image':b['IMAGE'],'imagePullPolicy':'Never',
         'command':['sleep','570'],'volumeMounts':mounts,'securityContext':{'allowPrivilegeEscalation':False,
         'readOnlyRootFilesystem':True,'capabilities':{'drop':['ALL']}}}]}}
    policy={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':name},
            'spec':{'podSelector':{'matchLabels':labels},'policyTypes':['Ingress','Egress'],'ingress':[],'egress':[]}}
    return namespace,name,pod,policy


from contextlib import contextmanager
@contextmanager
def attach(node,role):
    namespace,name,pod,policy=holder(node,role)
    created=False
    k(namespace,'create','-f','-',stdin=json.dumps(policy))
    try:
        k(namespace,'create','-f','-',stdin=json.dumps(pod))
        created=True
        k(namespace,'wait','--for=condition=Ready','pod/'+name,'--timeout=50s')
        require(get(namespace,'pod',name)['spec']['nodeName']==node,'holder misplaced')
        yield ['kubectl','-n',namespace,'exec',name,'--','sh','-ec']
    finally:
        if created:
            k(namespace,'delete','pod',name,'--ignore-not-found','--timeout=45s')
        k(namespace,'delete','networkpolicy',name,'--ignore-not-found')


if __name__=='__main__':
    m['stage']['preflight']()
    ensure_volumes()
    with attach(m['new'],'runtime') as cmd:
        subprocess.run(cmd+['cd /vol/runtime; test -x bin/coder; sha256sum --quiet -c SHA256SUMS'],check=True)
    print('PASS runtime read-only volume',flush=True)
    with attach(m['new'],'target') as cmd:
        subprocess.run(cmd+['for d in /vol/pg /vol/backups; do test -z "$(ls -A "$d")"; f=$(mktemp "$d/.probe-XXXXXX"); rm "$f"; done'],check=True)
    print('PASS empty writable PG volumes',flush=True)
