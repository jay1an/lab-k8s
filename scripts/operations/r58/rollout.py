"""Enable jobs for the existing three student namespaces. Preserve account budgets and running workspaces."""
import copy
import fcntl
import json
import os
from pathlib import Path
import sys
import time

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import templates as mod
import services as svc
import scope
import template_test as test
from services import ns,k,require,policy,runtime,owner,members,versions,pin

original='workspace-images-7002ba266469'
pinned={mod.r.cpu:'b1d32343-bdd2-4fa8-bf36-f45511e1f95b',mod.r.gpu:'ee3c3d1e-78ba-4fa6-8575-0a4b38f7b1e9'}


def read(*args):
    return json.loads(k(*args,'-o','json'))


def active():
    with mod.tpl.w.login(mod.tpl.w.a) as session:
        ids={n:mod.tpl.w.api(session,'/api/v2/templates/'+mod.r.old[n]['template_id'])['active_version_id'] for n in versions}
    require(ids in (pinned,versions),'active versions drift')
    return ids


def preflight():
    require(svc.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','scope')
    require({n:mod.version(n) for n in versions}==versions and {n:mod.src.version(n) for n in versions}==pinned,'version drift')
    for env in test.choices:
        receipt=json.loads(test.receipt(env).read_text())
        require(receipt['verified'] and receipt['deleted'] and receipt['vid']==versions[
            mod.r.gpu if env=='gpu' else mod.r.cpu] and (env!='gpu' or receipt['restored']),'unverified workspace')
    info=json.loads(test.t.store.read_text())
    require(info['restored'] and info['independent'] and info['clean'] and info['deleted'] and
            set(('hold','ok','revoke','error','queued','missing','cancel','timeout'))<=set(info['verified'].values()),
            'unfinished trial')
    existing=svc.current(ns[runtime],runtime)['spec']['containers'][0]
    ids,=[a.split('=',1)[1].split(',') for a in existing['args'] if a.startswith('--pilot-owners=')]
    require(set(members)<=set(ids),'workspace scope')
    claims,=[json.loads(v['value']) for v in svc.current(policy,policy)['spec']['containers'][0]['env']
        if v['name']=='LAB_PUBLIC_VOLUME_CLAIMS']
    for i,user in enumerate(members):
        name='coder-u-'+user
        rows=read('-n',name,'get','pvc')['items']
        public={v['metadata']['name'] for v in rows if v['metadata']['name'] in ('datasets','models')
            and v['status']['phase']=='Bound' and v['spec']['accessModes']==['ReadOnlyMany']}
        require(set(claims.get(user,[]))==public==(set() if i==0 else {'datasets','models'}),'claim drift')
        homes=[v for v in rows if v['metadata']['name']=='home-'+user.replace('-','')]
        require(len(homes)==1 and homes[0]['status']['phase']=='Bound' and
                homes[0]['spec']['storageClassName']=='lab-home-longhorn','home binding')
    require(len(set(members))==3 and owner not in claims,'roster')
    print('PASS inactive template receipts, account storage and existing public access')


def config(dry,verify=False):
    old=read('-n',policy,'get','cm',original)
    doc=json.loads(old['data']['images.json'])
    require(old['immutable'] and len(doc['templates'])==2 and
            {t['template_slug']:t['template_version_id'] for t in doc['templates']}==pinned,'previous catalog')
    new=copy.deepcopy(doc)
    for t in new['templates']:
        t['template_version_id']=versions[t['template_slug']]
    # Both manifests are explicitly approved. Policy returns only the active Coder version.
    bridge=dict(version=1,templates=doc['templates']+new['templates'])
    raw=json.dumps(bridge,sort_keys=True)
    name='workspace-images-'+mod.digest(raw.encode())[:12]
    cm=dict(apiVersion='v1',kind='ConfigMap',metadata=dict(namespace=policy,name=name),immutable=True,data={'images.json':raw})
    result=k('-n',policy,'get','cm',name,'--ignore-not-found','-o','json')
    if not result:
        require(not verify,'missing catalog')
        result=k('create','--dry-run='+('server' if dry else 'none'),'-o','json','-f','-',obj=cm)
    live=json.loads(result)
    require(live['immutable'] and live['data']==cm['data'] and not live.get('binaryData'),'catalog drift')
    return name,new


def candidate(app,manifest):
    before=svc.current(ns[app],app)
    require(before['metadata']['annotations'][svc.versionKey]==svc.binaries[app],'unexpected binary')
    after=copy.deepcopy(before)
    c,=after['spec']['containers']
    row,=[v for v in c['env'] if v['name']==svc.scope[app]]
    require(row['value'].split(',') in ([owner],members),'scope drift')
    row['value']=','.join(members)
    if app==policy:
        vol,=[v for v in after['spec']['volumes'] if v['name'].startswith('workspace-images-')]
        mount,=[m for m in c['volumeMounts'] if m['mountPath']=='/etc/lab-images']
        require(vol['name']==vol['configMap']['name']==mount['name'] and vol['name'] in (original,manifest) and mount['readOnly'],'catalog path drift')
        mount['name']=vol['name']=vol['configMap']['name']=manifest
        interval,=[r for r in c['env'] if r['name']=='LAB_POLICY_GPU_REFRESH_INTERVAL']
        require(interval['value'] in ('60','10'),'interval drift')
        interval['value']='10'
    return before,after


def controller():
    for _ in range(50):
        leader=read('-n',ns[runtime],'get','lease',runtime)['spec'].get('holderIdentity','')
        current=k('-n',ns[runtime],'get','pod',leader,'--ignore-not-found','-o','json') if leader.startswith(runtime+'-') else ''
        if current:
            doc=json.loads(current)
            values=[row.get('value') for row in doc['spec']['containers'][0]['env'] if row['name']==svc.scope[runtime]]
            if not doc['metadata'].get('deletionTimestamp') and values==[','.join(members)]:
                count=[int(read('-n','coder-u-'+user,'get','quota','lab-runtime-budget')['spec']['hard']['pods']) for user in members]
                if count==[4,5,5]:
                    print('PASS active controller, admission and task Pod headroom',count)
                    return
        time.sleep(2)
    raise RuntimeError('runtime leader or projected quotas not ready')


def ensure(app,manifest,mode):
    before,after=candidate(app,manifest)
    def check():
        require(svc.configured(app)==members,'membership')
        if app==runtime:
            controller()
        else:
            svc.gateway_ready()
        if mode!='--verify':
            svc.health(True)
            svc.catalogs()
    if before==after:
        return check()
    require(mode!='--verify','rollout incomplete')
    svc.deploy(ns[app],app,before,after,check,dry=True)
    if mode=='--release':
        svc.deploy(ns[app],app,before,after,check)


def switch(rollback=False):
    old,new=(versions,pinned) if rollback else (pinned,versions)
    if active()==new:
        return pin.verify(new)
    require(active()==old,'promotion conflict')
    args=dict(body=mod.build,marker=mod.marker,old=mod.previous())
    with mod.maintenance() as token:
        mod.r.promote(token,rollback,**args)
        try:
            pin.verify(new)
        except BaseException:
            mod.r.promote(token,not rollback,**args)
            pin.verify(old)
            raise


def main(mode):
    preflight()
    if mode=='--restore-templates':
        return switch(True)
    dry=mode in ('--check','--verify')
    for user in members:
        scope.install(user,True,verify=mode=='--verify')
    label,new=config(True,verify=mode=='--verify')
    print('PASS catalog allows only R54 and R58 active versions',label)
    if not dry:
        require(active() in (versions,pinned),'unsupported version')
        for user in members:
            scope.install(user,False)
        require(config(False)[0]==label,'catalog drift')
        pin.catalog.register(new,'r58')
    for app in (runtime,policy):
        ensure(app,label,mode)
    if mode=='--release':
        switch()
    if mode not in ('--check','--prepare'):
        require(config(True)[0]==label and active()==versions,'rollout incomplete')
        if mode=='--verify':
            pin.verify(versions)
        svc.health(True)
        svc.runtime_health()
        print('PASS CLI templates and GPU job entry on three accounts without changing compute limits')


if __name__=='__main__':
    os.umask(0o077)
    require(len(sys.argv)==2 and sys.argv[1] in ('--check','--prepare','--release','--restore-templates','--verify'),'mode')
    with (svc.build.target/'trial.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main(sys.argv[1])
