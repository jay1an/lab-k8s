"""Apply the local IdP path and a read-only receipt claim. Enable the app separately."""
import copy
import hashlib
import json
from pathlib import Path
import runpy
import secrets
import subprocess
import sys

here=Path(__file__).resolve().parent
r=runpy.run_path(str(here/'cloud_release.py'))
c,k,t,check=(r[n] for n in ('c','k','trial','check'))
claim='lab-cloud-paper-receipts-02'
dest='/paper-receipts'
path='research-archive/manifests/lab-papers-v1/receipts'
volume=dict(name='paper-receipts',persistentVolumeClaim={'claimName':claim,'readOnly':True})
mount=dict(name='paper-receipts',mountPath=dest,readOnly=True)
app_dir=here.parents[2]/'deploy/coder-candidate/r45/thesis/lab_papers'
app='/var/www/html/custom_apps/lab_papers'


def receipts(name,role):
    rows=t['execute'](name,role,['cat','/proc/self/mountinfo']).decode().splitlines()
    row,=[s.split() for s in rows if s.split()[4]==dest]
    i=row.index('-')
    check(row[i+1]=='nfs4' and 'ro' in row[5].split(',') and
          (row[i+2].rstrip('/')+'/'+row[3].lstrip('/')).rstrip('/')=='192.168.1.201:/nas/'+path,
          'wrong receipts bind')
    t['execute'](name,role,['sh','-ec','test -r /paper-receipts && test -x /paper-receipts'])


def prepare():
    _,pv,pvc=c['volume']('archive')
    pv['local']['path']=str(c['rt']['base']/path)
    pv['claimRef']['name']=pvc['volumeName']=claim
    c['ensure']('PersistentVolume',claim,pv)
    c['ensure']('PersistentVolumeClaim',claim,pvc)
    k('wait','--for=jsonpath={.status.phase}=Bound','pvc/'+claim,'--timeout=40s')
    name='paper-volume-'+secrets.token_hex(4)
    pod=c['probe'](name)
    pod['metadata']['labels']={'app':'paper-volume-probe'}
    spec=pod['spec']
    spec['volumes']=[volume]
    spec['containers']=spec['containers'][:1]
    spec['containers'][0]['volumeMounts']=[mount]
    k('create','-f','-',stdin=json.dumps(pod))
    try:
        k('wait','--for=condition=Ready','pod/'+name,'--timeout=60s')
        receipts(name,'check')
        print('PASS 02 read-only receipt bind, UID 99')
    finally:
        k('delete','pod',name,'--timeout=40s')


def updated(old):
    new=copy.deepcopy(old)
    spec=new['spec']
    check(spec['hostAliases']==[{'ip':'192.168.1.205','hostnames':['idp.lab.apple1ab.site']}],
          'unexpected IdP mapping')
    spec['hostAliases'][0]['ip']='192.168.1.206'
    role,=[x for x in spec['containers'] if x['name']=='app']
    check(not any(v['name']==volume['name'] for v in spec['volumes']),'already patched')
    spec['volumes'].append(volume)
    role['volumeMounts'].append(mount)
    return new


def replace(old,new):
    arg=[dict(op='test',path='/spec/template',value=old),dict(op='replace',path='/spec/template',value=new)]
    k('patch','sts/cloud','--type=json','-p',json.dumps(arg))
    k('delete','pod','cloud-0','--ignore-not-found','--timeout=120s')
    k('wait','--for=create','pod/cloud-0','--timeout=60s')
    k('wait','--for=condition=Ready','pod/cloud-0','--timeout=150s')


def rollout():
    prepare()
    sts=json.loads(k('get','sts/cloud','-o','json'))
    check(sts['status'].get('readyReplicas')==sts['spec']['replicas']==1 and
          sts['spec']['updateStrategy']['type']=='OnDelete' and sts['metadata']['labels']==c['owner'],
          'unexpected production owner or state')
    old=sts['spec']['template']
    new=updated(old)
    t['execute']('cloud-0','app',['curl','-fsS','--noproxy','*','--max-time','6','--resolve',
        'idp.lab.apple1ab.site:443:192.168.1.206','-o','/dev/null',
        'https://idp.lab.apple1ab.site/realms/lab-candidate/.well-known/openid-configuration'])
    try:
        replace(old,new)
        receipts('cloud-0','app')
        with t['forward']('cloud-0') as conn:
            t['check_http'](conn,True)
    except BaseException:
        current=json.loads(k('get','sts/cloud','-o','json'))['spec']['template']
        if current==new:
            print('Restoring previous template on same 02 volumes')
            replace(new,old)
        raise
    print('PASS Nextcloud OIDC on 02 and read-only receipt volume')


def occ(*args):
    return t['execute']('cloud-0','app',['php','/var/www/html/occ',*args]).decode().strip()


def stage():
    receipts('cloud-0','app')
    check('lab_papers' not in json.loads(occ('app:list','--output=json'))['enabled'],'already enabled')
    def execute(*args):
        return t['execute']('cloud-0','app',list(args))
    target='/var/www/html/custom_apps/.paper-candidate-'+secrets.token_hex(5)
    files=[p for p in app_dir.rglob('*') if p.is_file()]
    check(len(files)==4 and all(p.suffix in ('.php','.xml') for p in files)
          and not any(p.is_symlink() for p in app_dir.rglob('*')),'unexpected app tree')
    execute('sh','-ec','test ! -e "$1" && test ! -L "$1" && mkdir -m 700 "$2"','stage',app,target)
    t['stream_tree']('cloud-0',app_dir,target)
    for src in files:
        name=target+'/'+str(src.relative_to(app_dir))
        check(execute('sha256sum',name).split()[0].decode()==hashlib.sha256(src.read_bytes()).hexdigest(),
              'app transfer mismatch')
        if src.suffix=='.php':
            execute('php','-l',name)
    execute('mv','-T',target,app)
    print('PASS paper app files staged, still disabled')


def enable():
    receipts('cloud-0','app')
    for unit in ['lab-paper-receiver','lab-paper-receiver-audit']:
        subprocess.run(['systemctl','is-active',unit+'.timer'],check=True)
    for src in app_dir.rglob('*'):
        if src.is_file():
            remote=app+'/'+str(src.relative_to(app_dir))
            check(t['execute']('cloud-0','app',['sha256sum',remote]).split()[0].decode()==
                  hashlib.sha256(src.read_bytes()).hexdigest(),'deployed app drift')
    check('lab_papers' not in json.loads(occ('app:list','--output=json'))['enabled'],'already enabled')
    occ('config:app:set','lab_papers','receipt_root','--value='+dest)
    check(occ('config:app:get','lab_papers','receipt_root')==dest,'receipt config mismatch')
    occ('app:enable','lab_papers')
    check('lab_papers' in json.loads(occ('app:list','--output=json'))['enabled'],'enable failed')
    print('PASS lab_papers enabled')


if __name__=='__main__':
    {'--prepare':prepare,'--rollout':rollout,'--stage':stage,'--enable':enable}[sys.argv[1]]()
