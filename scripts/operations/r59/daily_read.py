"""Compare the Runtime read-only collector to current NAS backup metadata. No file, credential or backup content reads."""
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import subprocess
import sys

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'r58'))
import services as svc
import home_daily as daily
from services import require,k

def targets():
    homes=daily.enable(False)
    fresh=daily.latest(homes)
    require(len(homes)==len(fresh)==4,'expected four current protected volumes')
    rows=svc.tpl.t.trial_support.sql("SELECT coder_user_id,volume_name,init_pvc_uid FROM homes WHERE backend_kind='longhorn' and status='READY' ORDER BY 1;").splitlines()
    samples=[]
    backups=daily.get('backups.longhorn.io')['items']
    job=daily.get('recurringjobs.longhorn.io',daily.JOB)
    path='/apis/longhorn.io/v1beta2/namespaces/longhorn-system/'
    for row in rows:
        owner,pvname,pvcuid=row.split('|')
        ns='coder-u-'+owner
        claim='home-'+owner.replace('-','')
        pvc=json.loads(k('-n',ns,'get','pvc',claim,'-o','json'))
        pv=daily.get('pv',pvname)
        handle=pv['spec']['csi']['volumeHandle']
        require(pvc['metadata']['uid']==pvcuid and handle in fresh,'binding drift')
        records=[b for b in backups if b['status'].get('volumeName')==handle]
        latest=max(b['status']['backupCreatedAt'] for b in records if b['status']['state']=='Completed' and
                   b['status'].get('labels',{}).get('RecurringJob')==daily.JOB)
        now=datetime.now(timezone.utc)
        require(0<(now-datetime.fromisoformat(latest)).total_seconds()<30*3600,'daily backup stale')
        samples.append(dict(Target=dict(PlatformDaily=True,OwnerID=owner,Namespace=ns,Claim=claim,ObservedAt=now.isoformat()),
            Objects={'/api/v1/namespaces/'+ns+'/persistentvolumeclaims/'+claim:pvc,
                '/api/v1/persistentvolumes/'+pvname:pv,path+'volumes/'+handle:homes[handle],
                path+'recurringjobs/'+daily.JOB:job,path+'backups':records},
            Want=datetime.fromisoformat(latest).strftime('%Y-%m-%dT%H:%M:%S.%fZ')))
    users={s['Target']['OwnerID'] for s in samples}
    admin,=[a for a,_ in svc.p.identity.cloud['accounts']() if a['username']=='r8-admin']
    require(len(samples)==4 and users==set(svc.members+[admin['coder_user_id']]),'daily owner scope changed')
    return samples


def check():
    samples=targets()
    root=svc.build.root
    binary=root/'target/r59/daily-read-test'
    subprocess.run([root.parent/'tools/go/bin/go','test','-c','-o',binary,'./internal/homebackup'],
        cwd=root/'services/lab-runtime',check=True,env=dict(os.environ,GOPROXY='off',GOTOOLCHAIN='local'))
    subprocess.run([binary,'-test.run','^TestDailyOfflineReadback$','-test.v'],check=True,
        input=json.dumps(samples),text=True,env=dict(os.environ,LAB_TEST_DAILY_STDIN='1'),timeout=60)
    return {s['Target']['OwnerID']:s['Want'] for s in samples}


if __name__=='__main__':
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    check()
