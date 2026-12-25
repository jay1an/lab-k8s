"""One anchored pilot volume, same Longhorn backup store as Home, separate membership."""
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import home_daily as lh
from home_daily import check, get, k

JOB='lab-exchange-daily'
GROUP='lab-exchange'
LABEL='recurring-job-group.longhorn.io/'+GROUP
SPEC=dict(lh.SPEC,name=JOB,groups=[GROUP],cron='35 18 * * *',labels={'lab.example/purpose':JOB})
VOL='volumes.longhorn.io'
RJ='recurringjobs.longhorn.io'


def patch(v,field,value):
    k('patch',VOL,v['metadata']['name'],'--type=json','-p',json.dumps([
        dict(op='test',path='/metadata/resourceVersion',value=v['metadata']['resourceVersion']),
        dict(op='replace',path='/spec/'+field,value=value)]))


def policy(anchor,apply=False,*,verified_detached=False,receipts=None):
    name=anchor['volume_handle']
    check(name=='pvc-'+anchor['pvc_uid'],'volume anchor')
    pv=get('pv',name)['spec']
    ref=pv['claimRef']
    check((ref['uid'],ref['namespace'],ref['name'])==(anchor['pvc_uid'],anchor['namespace'],anchor['claim'])
          and pv['csi']['driver']=='driver.longhorn.io' and pv['csi']['volumeHandle']==name
          and pv['storageClassName']=='lab-exchange-longhorn' and pv['persistentVolumeReclaimPolicy']=='Retain','PV')
    target=get('backuptargets.longhorn.io','nas-main')
    check(target['status']['available'] and target['spec']['backupTargetURL'].split('?')[0]
          =='nfs://192.168.1.201:/nas/longhorn-backup','NAS')
    vols={v['metadata']['name']:v for v in get(VOL)['items']}
    root=receipts or Path(__file__).resolve().parents[2]/'target'
    known={name}
    for folder in ('r50-acceptance','r50-r22a','r50-r22b'):
        file=root/folder/'volume.json'
        if file.exists():
            known.add(json.loads(file.read_text())['volume_handle'])
    for file in (root/'r79-operator/volumes').glob('*/*/volume.json'):
        row=json.loads(file.read_text())
        handle=row['volume_handle']
        if handle in vols:
            status=vols[handle]['status']['kubernetesStatus']
            check(handle=='pvc-'+row['pvc_uid'] and row['namespace']=='coder-u-'+row['binding']['coder_uuid']
                  and row['claim']=='exchange-'+file.parent.parent.name
                  and (status['namespace'],status['pvcName'],status['pvName'])==(row['namespace'],row['claim'],handle),
                  'student receipt mismatch')
            known.add(handle)
    check(all(n in known or v['metadata']['labels'].get(LABEL)!='enabled' for n,v in vols.items()),'foreign member')
    v=vols[name]
    status=v['status']['kubernetesStatus']
    check(status['namespace']==ref['namespace'] and status['pvcName']==ref['name'] and
          status['pvName']==name and v['spec']['size']==str(10*1024**3),'volume identity')
    jobs={j['metadata']['name']:j for j in get(RJ)['items']}
    check(all(n==JOB or GROUP not in (j['spec'].get('groups') or []) for n,j in jobs.items()),'group reused')
    if apply:
        detached = (verified_detached and v['status'].get('state')=='detached'
                    and v['status']['robustness']=='unknown' and v['spec']['numberOfReplicas']==2
                    and get('settings.longhorn.io','allow-recurring-job-while-volume-detached')['value']=='true')
        check(detached or v['status']['robustness']=='healthy','not healthy')
        if v['spec']['backupTargetName']=='default':
            check(not v['status'].get('lastBackup'),'existing backup')
            patch(v,'backupTargetName','nas-main')
            v=get(VOL,name)
        check(v['spec']['backupTargetName']=='nas-main','target')
        if JOB not in jobs:
            k('create','-f','-',obj=dict(apiVersion='longhorn.io/v1beta2',kind='RecurringJob',
                metadata=dict(name=JOB,namespace=lh.NS),spec=SPEC))
    job=get(RJ,JOB)
    check(all(job['spec'].get(a)==b for a,b in SPEC.items()) and not job['spec'].get('parameters'),'schedule drift')
    if apply and v['metadata']['labels'].get(LABEL)!='enabled':
        v=get(VOL,name)
        k('label',VOL,name,LABEL+'=enabled','--resource-version='+v['metadata']['resourceVersion'])
        time.sleep(2)
        v=get(VOL,name)
    check(v['metadata']['labels'].get(LABEL)=='enabled' and v['spec']['backupTargetName']=='nas-main','unprotected')
    cron=get('cronjob',JOB)['spec']
    check(cron['schedule']==SPEC['cron'] and not cron.get('suspend'),'cron inactive')
    return {name:v}


def backup(anchor):
    vols=policy(anchor)
    previous=lh.latest(vols,JOB)
    name=anchor['volume_handle']
    job='exchange-check-'+str(time.time_ns())
    print(k('create','job',job,'--from=cronjob/'+JOB))
    for _ in range(90):
        status=get('job',job)['status']
        check(not any(c['type']=='Failed' and c['status']=='True' for c in status.get('conditions',[])),'backup job failed')
        if status.get('succeeded'):
            current=lh.latest(vols,JOB).get(name)
            if current and current['url']!=previous.get(name,{}).get('url'):
                print('PASS NAS restore point',current['snapshotCreatedAt'],'new bytes',current.get('newlyUploadDataSize'))
                return current
        time.sleep(2)
    raise RuntimeError('backup timeout')


def trial(anchor):
    import exchange_cloud_live as cloud
    import home_restore_test as restore
    cloud.binding()
    cloud.prepare()
    cloud.probe()
    cloud.stage()
    check(restore.get('networkpolicy','isolate-trial')['spec']==dict(podSelector={},policyTypes=['Ingress','Egress']),
          'restore isolation')
    policy(anchor,True)
    saved=[]
    def marker(filename,digest):
        saved.append((filename,digest,backup(anchor)))
    cloud.test(marker)
    (filename,digest,first),=saved
    second=backup(anchor)
    for s,present in [(first,True),(second,False)]:
        reader=f"""
import os, hashlib, stat
p='/restore/files'
assert os.statvfs(p).f_flag & os.ST_RDONLY
assert os.lstat(p).st_uid==os.getuid() and stat.S_IMODE(os.lstat(p).st_mode)==0o700
f=p+'/' + {filename!r}
assert os.path.lexists(f)=={present!r}
if {present!r}:
    with os.fdopen(os.open(f,os.O_RDONLY|os.O_NOFOLLOW),'rb') as stream:
        assert hashlib.sha256(stream.read()).hexdigest()=={digest!r}
print(os.getuid(),'read',int({present!r}),65539*int({present!r}),0)
"""
        restore.restore(s,uid=anchor['binding']['posix_uid'],reader=reader)
    print('PASS two isolated restores: authenticated upload present, then absent')


if __name__=='__main__':
    if sys.argv[1:]==['--trial']:
        from exchange_ready import directory, evidence
        evidence()
        trial(json.loads((directory/'volume.json').read_text()))
    else:
        check(sys.argv[1:]==['--fresh'],'expected --fresh or --trial')
        vols={}
        for name in ('acceptance','r22a','r22b'):
            path=Path(__file__).resolve().parents[2]/'target'/('r50-'+name)/'volume.json'
            vols.update(policy(json.loads(path.read_text())))
        check(len(vols)==3,'missing student volume')
        check(set(lh.latest(vols,JOB))==set(vols),'missing exchange backup within 30h')
        print('PASS three exchange backups fresh')
