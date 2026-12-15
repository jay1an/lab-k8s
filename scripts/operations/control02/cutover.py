"""Cold migration between retained local volumes. Only one production PG instance at a time."""
from pathlib import Path
import concurrent.futures as cf
import argparse,hashlib,json,os,runpy,subprocess,time
here=Path(__file__).resolve().parent
v=runpy.run_path(str(here/'volumes.py'))
m,b,ns=v['m'],v['b'],v['ns']
old,new=m['old'],m['new']
require,k,get,patch=v['require'],v['k'],v['get'],m['patch']
apps=['idp','policy','coder']


def query(db,statement):
    return k(ns,'exec','postgres-0','--','psql','-U','candidate_bootstrap_admin','-XAt',
             '-v','ON_ERROR_STOP=1','-d',db,'-c',statement)


def counts():
    return {db:query(db,'SELECT '+','.join('(select count(*) from '+t+')' for t in tables))
            for db,tables in b['DBS'].items()}


def template(obj,node):
    patchspec=m['placement'](node)
    spec=obj['spec']['template']['spec']
    if 'volumes' in spec and any('persistentVolumeClaim' in volume for volume in spec['volumes']):
        vols=json.loads(json.dumps(spec['volumes']))
        for vol in vols:
            if 'persistentVolumeClaim' not in vol:
                continue
            pvc=vol['persistentVolumeClaim']
            name=pvc['claimName'].removesuffix('-02')
            require(name in [x[1] for x in v['claims']],'unknown PVC')
            pvc['claimName']=name+('-02' if node==new else '')
        patchspec['volumes']=vols
    return {'spec':{'template':{'spec':patchspec}}}


def offline():
    require(query('postgres',"SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend' AND pid<>pg_backend_pid()")=='0',
            'unexpected PG connections during freeze')


def plans():
    m['stage']['preflight']()
    m['portal_health']()
    require(query('coder_candidate_r8','SELECT count(*) FROM provisioner_jobs WHERE completed_at IS NULL AND canceled_at IS NULL')=='0',
            'active provisioning job')
    require(query('postgres','SELECT system_identifier FROM pg_control_system()')=='7709006589458862107','PG identity changed')
    require(get(ns,'pod','postgres-0')['spec']['nodeName']==old,'not on 01')
    v['ensure_volumes']()
    result={}
    for app in ['postgres',*apps]:
        namespace,name,port=(ns,'postgres',0) if app=='postgres' else m['apps'][app]
        kind='sts' if app=='postgres' else 'deployment'
        d=get(namespace,kind,name)
        require(d['spec']['replicas']==d['status']['readyReplicas']==1,'source not ready')
        require(d['spec']['template']['spec']['nodeSelector']==m['placement'](old)['nodeSelector'],'placement drift')
        if app!='postgres':
            m['policy'](app)
        for node in (old,new):
            body=template(d,node)
            patch(namespace,kind,name,body,True)
            result[app,node]=(namespace,kind,name,body)
    return result


def parallel(fn, workloads=apps):
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fn,workloads))


def scale(app,n):
    namespace,name,_=m['apps'][app]
    k(namespace,'scale','deployment',name,'--replicas='+str(n))
    if n:
        k(namespace,'rollout','status','deployment/'+name,'--timeout=160s')
    else:
        labels=get(namespace,'deployment',name)['spec']['selector']['matchLabels']
        selector=','.join(key+'='+val for key,val in labels.items())
        for _ in range(60):
            if not k(namespace,'get','pods','-l',selector,'-o','name'):
                return
            time.sleep(1)
        raise RuntimeError(app+' not fully stopped')


def stop_pg():
    k(ns,'scale','sts','postgres','--replicas=0')
    for _ in range(60):
        if not k(ns,'get','pod','postgres-0','--ignore-not-found','-o','name'):
            return
        time.sleep(1)
    raise RuntimeError('postgres did not stop')


def start_pg(node):
    k(ns,'scale','sts','postgres','--replicas=1')
    k(ns,'rollout','status','sts/postgres','--timeout=110s')
    require(get(ns,'pod','postgres-0')['spec']['nodeName']==node,'postgres on wrong node')
    for _ in range(30):
        try:
            if query('postgres','SELECT system_identifier FROM pg_control_system()')=='7709006589458862107':
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(1)
    raise RuntimeError('database startup failed')


def transfer(dst):
    prefix='cd /vol/pg; '
    subprocess.run(dst+[prefix+'test -z "$(ls -A)"'],check=True)
    with v['attach'](old,'source') as src:
        verify=prefix+'''export LC_ALL=C
test "$(cat 18/docker/PG_VERSION)" = 18
test ! -e 18/docker/postmaster.pid
pg_controldata 18/docker | grep -Eq '^Database cluster state: +shut down$'
test -z "$(find 18/docker ! -type f ! -type d -print -quit)"
find 18/docker -type f -print0 | sort -z | xargs -0 sha256sum'''
        baseline=subprocess.check_output(src+[verify],timeout=80)
        require(len(baseline.splitlines())>100,'incomplete source')
        with subprocess.Popen(src+[prefix+'tar -cf - 18/docker'],stdout=subprocess.PIPE) as reader:
            writer=dst.copy()
            writer.insert(writer.index('exec')+1,'-i')
            try:
                subprocess.run(writer+[prefix+'umask 077; tar --no-same-owner -xpf -; sync -f 18/docker'],stdin=reader.stdout,check=True,timeout=240)
            finally:
                reader.stdout.close()
            require(reader.wait(timeout=20)==0,'copy failed')
        require(subprocess.check_output(dst+[verify],timeout=80)==baseline,'source/target checksum mismatch')
        subprocess.run(dst+[prefix+'pg_checksums --check -D 18/docker >/dev/null'],check=True,timeout=90)
        print('PASS clean stop, physical file digests',len(baseline.splitlines()),'and page checksums',flush=True)


def apply(plan):
    clients_started=False
    pg_stopped=False
    with v['attach'](new,'target') as dst:
        subprocess.run(dst+['test -z "$(ls -A /vol/pg)"; command -v pg_checksums; command -v pg_controldata'],check=True)
    try:
        print('Freezing application writes',flush=True)
        parallel(lambda app:scale(app,0))
        offline()
        baseline=counts()
        b['cycle']('pg','test')
        offline()
        print('Stopping 01 PG',flush=True)
        pg_stopped=True
        stop_pg()
        with v['attach'](new,'target') as dst:
            transfer(dst)
        patch(*plan['postgres',new])
        start_pg(new)
        require(baseline==counts(),'restored table counts changed')
        print('PASS DB identity and eleven counts on 02',flush=True)
        for app in apps:
            patch(*plan[app,new])
        clients_started=True
        # Wait for Keycloak discovery before Coder initializes OIDC.
        parallel(lambda app:scale(app,1), ['idp','policy'])
        scale('coder',1)
    except BaseException:
        if not clients_started:
            print('No writers on 02. Restoring original placement.',flush=True)
            if pg_stopped:
                stop_pg()
                patch(*plan['postgres',old])
                start_pg(old)
            for app in apps:
                patch(*plan[app,old])
            parallel(lambda app:scale(app,1))
        else:
            print('02 authoritative, never restart stale PG on 01. Check application rollouts.',flush=True)
        raise
    print('PASS 02 single writer; applications ready',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    plan=plans()
    if args.apply:
        apply(plan)
    else:
        print('Preflight only. Tunnel policies staged. No writes stopped.')
