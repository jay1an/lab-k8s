"""Roll the bounded CSI grace period through QA, then the existing three workspace owners."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import time

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'r59'))
import grants
from grants import daily,svc
from services import k,require,runtime,ns

revision='f8dd685d67d41fb24120a7e038313432d6d6b66c'
digest='2422bcf655d0887c17bba3495be420b780d0f1babd28a61155c995217836e501'
prior_grace='fee7473dd3bdb19370d4b6bfd5dd5b8efe22345b9859f091c7b60a66f9af075f'
previous=daily.digests[runtime]
image='lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76'
flag='LAB_RUNTIME_HOME_GRACE_OWNERS'
pilot=[svc.owner]
members=svc.members


def read(*args):
    return json.loads(k('get',*args,'-o','json'))


def preflight():
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    priority=read('priorityclass','lab-batch')
    require(priority['value']==-10 and priority['preemptionPolicy']=='Never','priority class')
    for node in ['lab-t4-01','lab-t4-02']:
        x=read('node',node)
        require(x['metadata']['labels']['lab.example/role']=='compute' and not x['spec'].get('unschedulable') and
                any(s['type']=='Ready' and s['status']=='True' for s in x['status']['conditions']) and
                any(image in item['names'] for item in x['status']['images']),'compute cache or readiness')
    require(svc.configured(runtime)==members,'training membership')
    for account in members:
        claim='home-'+account.replace('-','')
        x=read('pvc',claim,'-n','coder-u-'+account)
        m=x['metadata']
        require(not m.get('deletionTimestamp') and m['labels']['lab.example/owner-id']==account and
                x['spec']['storageClassName']=='lab-home-longhorn' and x['spec']['accessModes']==['ReadWriteMany'] and
                x['spec']['volumeName']=='pvc-'+m['uid'] and x['status']['phase']=='Bound','claim drift')
    print('PASS existing Home bindings, non-preempting priority and pinned image on both nodes')


def scope(t):
    c,=t['spec']['containers']
    rows=[x for x in c['env'] if x['name']==flag]
    require(len(rows)<=1,'duplicate scope')
    owners=rows[0]['value'].split(',') if rows else []
    require(owners in ([],pilot,members),'unrecognized grace scope')
    return owners


def budgets():
    return {owner:read('quota','lab-runtime-budget','-n','coder-u-'+owner)['spec']['hard'] for owner in members}


def expected(baseline,before,after):
    # Exact namespace management allowance. Policy grants and user CPU/GPU
    # decisions are independent. No Pod, GPU or storage grant is added.
    out={}
    for owner,hard in baseline.items():
        diff=int(owner in after)-int(owner in before)
        out[owner]=dict(hard)
        if not diff:
            continue
        for field in ('requests.','limits.'):
            cpu=hard[field+'cpu']
            require(cpu.endswith('m'),'CPU normalization')
            out[owner][field+'cpu']=str(int(cpu[:-1])+50*diff)+'m'
            for what,extra in [('memory',64<<20),('ephemeral-storage',1<<20)]:
                out[owner][field+what]=str(int(hard[field+what])+extra*diff)
    return out


def verify(owners,projected=None):
    t=svc.current(ns[runtime],runtime)
    require(t['metadata']['annotations'][svc.versionKey]==digest and scope(t)==owners,'runtime version or scope')
    svc.runtime_health(digest)
    if projected:
        for _ in range(12):
            if budgets()==projected:
                break
            time.sleep(1)
        else:
            raise RuntimeError('unexpected quota change')
    print('PASS Runtime scope',len(owners),'management allowance and owner isolation')
    grants.verify()


def main(mode):
    preflight()
    current=svc.current(ns[runtime],runtime)
    owners=scope(current)
    if mode=='verify':
        return verify(owners)
    prior=current['metadata']['annotations'].get(svc.versionKey)
    bundle,before,after,installed=svc.prepare(runtime,revision,previous=prior_grace if prior==prior_grace else previous,digest=digest)
    require(current==before and before['spec']['containers'][0]['env']==after['spec']['containers'][0]['env'],'unexpected configuration change')
    require(installed in (digest,prior_grace) or owners==[],'existing scope')
    wanted={'expand':members,'disable':[]}.get(mode,pilot)
    if mode=='upgrade':
        require(owners==members and installed in (prior_grace,digest),'missing active grace deployment')
    if mode in ('check','stage','upgrade') and owners:
        wanted=owners
    if installed==digest and wanted==owners:
        return verify(owners)
    require(mode!='expand' or (owners==pilot and installed==digest),'QA pilot required first')
    require(mode=='disable' or owners!=members or wanted==owners,'use disable to turn off')
    c,=after['spec']['containers']
    c['env']=[x for x in c['env'] if x['name']!=flag]
    if wanted:
        c['env'].append(dict(name=flag,value=','.join(wanted)))
    require(scope(after)==wanted,'target scope')
    if mode=='upgrade':
        require(c['env']==before['spec']['containers'][0]['env'],'upgrade must preserve all settings')
    if installed==digest:
        # Later changes affect only the allowlist and leave the binary in place.
        after=copy.deepcopy(before)
        after['spec']['containers'][0]['env']=c['env']
        require(scope(after)==wanted,'scope-only update')
    baseline=budgets()
    target=expected(baseline,owners,wanted)
    def check():
        verify(wanted,target)
    dry=mode=='check'
    bundle.install(dry=dry)
    svc.deploy(ns[runtime],runtime,before,after,check,dry=True)
    if dry:
        return
    if installed!=digest:
        svc.smoke(runtime,bundle,after)
    if mode=='stage':
        return
    require(not read('pods','-A','-l','lab.example/training-id')['items'],'training in progress')
    require(not read('pods','-n',svc.studentNS,'-l','lab.example/workspace-id')['items'],'QA workspace active')
    subprocess.run([sys.executable,'-IB',here.parent/'platform-backup/check.py'],check=True)
    svc.health(True)
    require(budgets()==baseline,'concurrent budget edit')
    svc.deploy(ns[runtime],runtime,before,after,check)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['check','stage','pilot','expand','upgrade','disable','verify'])
    main(parser.parse_args().mode)
