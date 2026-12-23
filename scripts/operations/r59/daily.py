"""Opt the four verified Home bindings into the existing read-only leader observer."""
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import time
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import daily_read, storage
from services import require,policy,runtime,ns,k
from daily_read import svc

revision='ad4df0c7fb548468c550e784816f61be01f7e333'
digests={policy:'3e8ff5d6359cc9e84da1a8745767cc4257ad53c98ead34565c0e914d9396a243',
         runtime:'4ecf84516190be21c4e5bd47a41768f4a05dc0e67c5219ead8a5bc36f2e87f82'}
previous={policy:storage.digest,runtime:svc.binaries[runtime]}


def verify_home(times):
    for _ in range(32):
        count=svc.tpl.t.trial_support.sql("""SELECT count(*) FROM home_backup_scheduled s
            JOIN homes h ON h.coder_user_id=s.owner_id AND h.volume_name=s.volume AND h.init_pvc_uid=s.pvc_uid
            WHERE s.job_name='coder-home-daily' AND s.state='success' AND s.observed_at > now()-interval '10 minutes'""").strip()
        if count=='4':
            break
        time.sleep(2)
    else:
        raise RuntimeError('daily observations pending, ready '+count)
    public=[a for a,_ in svc.p.identity.cloud['accounts']() if a['username'] in ('r22a','r22b','r8-admin')]
    for account in [svc.tpl.w.a]+public:
        with svc.tpl.w.login(account) as s:
            data=svc.p.identity.api(s,svc.p.platform+'/me/home/backup-settings')
            daily=data['scheduled']
            require(daily['platform_daily'] is True and daily['state']=='success' and
                    datetime.fromisoformat(daily['last_success_at'])==datetime.fromisoformat(times[account['coder_user_id']]) and
                    'volume' not in daily and 'pvc_uid' not in daily,'wrong schedule')
            print('PASS matched live daily timestamp',account['username'],daily['last_success_at'])


def verify(app,times):
    svc.gateway_ready(digests[policy])
    if app==runtime:
        svc.runtime_health(digests[runtime])
        verify_home(times)
    svc.health(True)
    storage.verify_storage()


def update(app,times,mode):
    pack,before,after,installed=svc.prepare(app,revision,previous=previous[app],digest=digests[app])
    env=after['spec']['containers'][0]['env']
    require(env==before['spec']['containers'][0]['env'] and svc.configured(app)==svc.members,'unexpected configuration')
    if app==runtime:
        observe={'LAB_HOME_BACKUP_OBSERVE_ENABLED':'1','LAB_HOME_BACKUP_OBSERVE_DAILY':'1',
                 'LAB_HOME_BACKUP_OBSERVE_OWNERS':','.join(sorted(times))}
        existing={r['name']:r.get('value') for r in env if r['name'] in observe}
        require(existing==(observe if installed==digests[app] else {}),'observer drift')
        if not existing:
            env.extend(dict(name=name,value=value) for name,value in observe.items())
    if installed==digests[app]:
        if mode=='--release':
            verify(app,times)
        return
    pack.install(dry=mode=='--check')
    def check():
        verify(app,times)
    svc.deploy(ns[app],app,before,after,check,dry=True)
    if mode=='--check':
        return
    svc.smoke(app,pack,after)
    if mode=='--release':
        svc.deploy(ns[app],app,before,after,check)


if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('--check','--stage','--release','--verify'),'mode')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    times=daily_read.check()
    mode=sys.argv[1]
    if mode=='--verify':
        verify(runtime,times)
    else:
        if mode=='--release':
            subprocess.run([sys.executable,'-IB',here.parent/'platform-backup/check.py'],check=True)
            svc.health(True)
        for app in (policy,runtime):
            update(app,times,mode)
