"""Offline staged service deployment. Preserve the existing identities, flags and image pins."""
import copy
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys
import time

here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(here.parent/'r57'),str(here.parent)]
import build
import pin
from pin import tpl,p,k,require,Release,deploy,current

policy='lab-policy'
runtime='lab-runtime'
resources='lab-resources'
services=[resources,policy,runtime]
binaries={
    runtime:'5d2b33dbdc75d85c36ec3e52cea3a6b90d97f2e662cd422837c3d200389bb619',
    policy:'7ef26d8b440fbeaf93e11e948ec063d2cdb5a49abf019bc94f45aa863fd759ce',
    resources:'3e4179f74b17b73731619701cb4204ffccb9db27bf34b209876c2c22bc7b0aa8'}
versionKey='lab.example/binary-sha256'
prior={resources:None,policy:'2226abeef596ea887d188a1bdc4cafd3d6f40b862d16e79d34f92a59882f44fd',runtime:'4def556e3cc2013a6978c20757e01d60f1296c8edb6804c8982e4338879c478b'}
bases={
    policy:'localhost/lab-policy@sha256:10bc5df1a39b5283cbcda23bb8a6835f08d761384d77b11b489630b4648bfcec',
    runtime:'localhost/lab-runtime@sha256:22cf937fa53924a4c04ade9dde1b9b3782a13a26ea0f00755e56ce306b913a7b',
    resources:'localhost/lab-resources@sha256:47753f55e43afef620969d85ef41d82cdaef2e752e5a7e9e22206c54ca575574'}
base01='localhost/lab-policy@sha256:ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238'
ns={runtime:'lab-runtime-system',resources:resources,policy:policy}
scope={runtime:'LAB_RUNTIME_TRAINING_OWNERS',policy:'LAB_POLICY_TRAINING_OWNERS'}
owner=tpl.owner
studentNS='coder-u-'+owner
require(owner=='5453e237-fd55-41db-9610-4eb255ae3283' and tpl.w.a['username']=='r44qaabf396','QA identity')


def prepare(app,rev=None,*,previous=None,digest=None):
    previous=previous or prior[app]
    digest=digest or binaries[app]
    rev=rev or build.revisions.get(app,build.revision)
    before=current(ns[app],app)
    c,=before['spec']['containers']
    node=before['spec']['nodeSelector']['kubernetes.io/hostname']
    require(c['image']==bases[app] and node==('lab-control-01' if app==runtime else 'lab-control-02'),'base drift')
    installed=before['metadata'].get('annotations',{}).get(versionKey)
    require(installed in (previous,digest),'unknown release '+app)
    exe=build.target/(app+'-'+rev[:12])
    if not exe.exists():
        build.build(app,rev)
    pack=Release(ns[app],app,exe.read_bytes(),digest)
    after=pack.template(before)
    # Use each host's existing immutable shell-equipped Policy base for the
    # offline, non-root install step even if the target image is distroless.
    init,=[x for x in after['spec']['initContainers'] if x['name']=='install-release']
    init['image']=base01 if app==runtime else bases[policy]
    if app==policy:
        serving=after['spec']['containers'][0]
        drain=dict(preStop=dict(sleep=dict(seconds=5)))
        require(serving.get('lifecycle',drain)==drain,'unexpected Policy lifecycle')
        serving['lifecycle']=drain
    if app in scope:
        env=after['spec']['containers'][0]['env']
        owners=[e for e in env if e['name']==scope[app]]
        if owners:
            require(owners==[dict(name=scope[app],value=','.join(configured(app)))],'different pilot owners')
        else:
            env.append(dict(name=scope[app],value=owner))
    return pack,before,after,installed


def smoke(app,pack,after):
    smoke=copy.deepcopy(after)
    smoke['spec']['containers'][0]['image']=base01 if app==runtime else bases[policy]
    if app==runtime:
        cmd=['/bin/sh','-ec','/opt/lab-release/app --help 2>&1 | grep -q training-owners']
    else:
        expected='LAB_POLICY_DATABASE_URL is required' if app==policy else 'LAB_RESOURCES_READ_TOKEN must be at least'
        cmd=['/bin/sh','-ec','output=$(/opt/lab-release/app 2>&1) && exit 1\ncase "$output" in *"'+expected+'"*) exit 0;; *) exit 1;; esac']
    pack.smoke(smoke,cmd)


members=tpl.src.owners
require(len(members)==3 and owner==members[0] and len(set(members))==3,'training users')
versions={tpl.r.cpu:'6eb57ab3-1256-4636-9d99-79ee2390c16d',tpl.r.gpu:'7697f150-f2a9-489a-a19e-8914176da394'}


def configured(app):
    env=current(ns[app],app)['spec']['containers'][0]['env']
    row,=[v for v in env if v['name']==scope[app]]
    ids=row['value'].split(',')
    require(ids in ([owner],members),'unknown training membership')
    return ids


def catalogs():
    with tpl.w.login(tpl.w.a) as s:
        active={n:tpl.w.api(s,'/api/v2/templates/'+tpl.r.old[n]['template_id'])['active_version_id'] for n in versions}
    require(active in (versions,{n:tpl.src.version(n) for n in versions}),'active template drift')
    pin.verify(active)


def health(training=False):
    with tpl.w.login(tpl.w.a) as s:
        for path in ('/workspaces','/resources/snapshot','/gpu-types'):
            result=p.identity.api(s,p.platform+path)
            if path=='/gpu-types':
                data=result['tiers']['standard']
                require(data.get('available') is not None,'unavailable GPU inventory')
                print('PASS workspace, resources, available GPUs',data['available'])
        if training:
            caps=p.identity.api(s,p.platform+'/training/capabilities')
            require(caps['enabled'] and caps['gpu_type']=='tesla-t4-16gb','training capabilities')
            require(isinstance(p.identity.api(s,p.platform+'/training/jobs')['items'],list),'training history')
    if training:
        active=configured(policy)
        rows=[u for u,_ in p.identity.cloud['accounts']() if u['username'] in ('r22a','r22b','r8-admin')]
        require(len(rows)==3 and {u['coder_user_id'] for u in rows if u['username']!='r8-admin'}==set(members[1:]),'check identities')
        for user in rows:
            with tpl.w.login(user) as s:
                enabled=user['coder_user_id'] in active
                require(p.identity.api(s,p.platform+'/training/capabilities')['enabled'] is enabled,'training scope')
                res=s.get(p.identity.base+p.platform+'/training/jobs',timeout=10,allow_redirects=False)
                require(res.status_code==(200 if enabled else 404),'task list visibility')
                if enabled:
                    require(isinstance(res.json()['items'],list),'task list format')
                print('PASS training',user['username'],'enabled',enabled)


def runtime_health(digest=None):
    digest=digest or binaries[runtime]
    for _ in range(42):
        lease=json.loads(k('-n',ns[runtime],'get','lease','lab-runtime','-o','json'))['spec']
        renew=datetime.fromisoformat(lease['renewTime'].replace('Z','+00:00'))
        hard=json.loads(k('-n',studentNS,'get','quota','lab-runtime-budget','-o','json'))['spec']['hard']
        leader=lease.get('holderIdentity','')
        row=k('-n',ns[runtime],'get','pod',leader,'--ignore-not-found','-o','json') if leader.startswith('lab-runtime-') else ''
        meta=json.loads(row)['metadata'] if row else {}
        if (not meta.get('deletionTimestamp') and meta.get('annotations',{}).get(versionKey)==digest and
            (datetime.now(timezone.utc)-renew).total_seconds()<15 and int(hard['pods'])==4):
            print('PASS active controller, one extra task Pod in QA namespace')
            break
        time.sleep(2)
    else:
        raise RuntimeError('no training projection')
    subprocess.run([sys.executable,'-IB',build.root/'scripts/review/r58/job_check.py'],check=True)


def gateway_ready(digest=None):
    digest=digest or binaries[policy]
    # Rollout status may precede edge convergence. Check an idempotent, anonymous
    # request only. Never retry operations that create credentials or other writes.
    # A Ready replica is not sufficient while the old gateway connection can
    # still reuse a terminating pod during preStop.
    expected=','.join(configured(policy))
    for _ in range(42):
        rows=json.loads(k('-n',policy,'get','pods','-l','app.kubernetes.io/name=lab-policy','-o','json'))['items']
        if rows and all(not pod['metadata'].get('deletionTimestamp') and
            pod['metadata']['annotations'].get(versionKey)==digest and
            [v.get('value') for v in pod['spec']['containers'][0]['env'] if v['name']==scope[policy]]==[expected] and
            any(c['type']=='Ready' and c['status']=='True' for c in pod['status']['conditions']) for pod in rows):
            break
        time.sleep(1)
    else:
        raise RuntimeError('older Policy replica has not drained')
    good=0
    for _ in range(16):
        r=subprocess.run(['curl','--noproxy','*','--silent','--max-time','3','--output','/dev/null',
            '--write-out','%{http_code}',p.identity.base+p.platform+'/me'],capture_output=True,text=True)
        require(r.stdout in ('000','401','502','503','504'),'unexpected anonymous Policy response')
        good=good+1 if r.returncode==0 and r.stdout=='401' else 0
        if good>=3:
            print('PASS gateway reaches Policy, anonymous access denied')
            return
        time.sleep(1)
    raise RuntimeError('Policy gateway unavailable')


def release(app,mode):
    pack,before,after,installed=prepare(app)
    def verify():
        if app==policy:
            gateway_ready()
        if app==runtime:
            runtime_health()
        health(app!=resources)
        catalogs()
    if installed==binaries[app]:
        print('Already running',app)
        if mode=='--release':
            verify()
        return
    pack.install(dry=mode=='--check')
    deploy(ns[app],app,before,after,verify,dry=True)
    if mode=='--check':
        return
    smoke(app,pack,after)
    if mode=='--release':
        deploy(ns[app],app,before,after,verify)


if __name__=='__main__':
    require(len(sys.argv)>=2 and sys.argv[1] in ('--check','--stage','--release','--verify'),'mode')
    mode=sys.argv[1]
    requested=sys.argv[2:] or services
    require(all(app in services for app in requested),'service')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    if mode=='--verify':
        health(True)
        catalogs()
        runtime_health()
    else:
        if mode=='--release':
            pin.first.owner()
            subprocess.run([sys.executable,'-IB',here.parent/'platform-backup/check.py'],check=True)
            health()
            schema=tpl.t.trial_support.sql('SELECT max(version) FROM schema_migrations;').strip()
            require(schema in ('33','34'),'unexpected policy schema')
        for service in requested:
            release(service,mode)
