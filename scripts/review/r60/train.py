"""Bounded, journalled R44 batch regression against the active CPU template."""
import fcntl
import json
import os
from pathlib import Path
import re
import sys

root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r58'))
import trial as t


def main(mode):
    t.require(mode in ('setup','status','hold','start','inspect','close','stop-task','run'),'test action')
    t.require(t.svc.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','wrong cluster')
    os.umask(0o077)
    t.store=root/'target/r60/batch.json'
    t.store.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    (root/'target/r59/browser').mkdir(mode=0o700,parents=True,exist_ok=True)
    with (t.folder/'trial.lock').open('a') as lock, (root/'target/r59/browser/lock').open('a') as browser:
        for file in (lock,browser):
            try:
                fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit('已有工作区验收正在运行')
        if mode=='run' and t.store.exists():
            # Preserve each closed trial. Never start over a partial teardown.
            old=json.loads(t.store.read_text())
            t.require(re.fullmatch(r'r58-[0-9a-f]{10}',old.get('name','')) and
                      all(old.get(k) is True for k in ('clean','deleted','revoked','restored','independent','installed')) and
                      old.get('pending') is None and old.get('pending_spec') is None and
                      old.get('verified',{}).get(old.get('last'))=='hold','resume the existing journal')
            archive=t.store.with_name('batch-'+old['name']+'-closed.json')
            t.require(not os.path.lexists(archive),'duplicate journal')
            t.store.rename(archive)
        fresh=mode in ('setup','run') and not t.store.exists()
        t.require(mode!='run' or fresh,'resume the existing journal')
        t.init('setup' if fresh else mode,current_cpu=True)
        with t.w.login(t.w.a) as s:
            t.require(t.w.read(s)['status']=='stopped' and t.w.a['username']=='r44qaabf396','original workspace')
            s.headers['X-CSRF-Token']=t.w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
            if fresh:
                t.require(t.ws.clean(s) and t.api(s,t.P+'/me')['usage']['limits']==t.baseline,'QA busy')
                t.require(t.api(s,t.P+'/gpu-types')['tiers']['standard']['available']>=2,'T4 busy')
                t.require(t.api(s,'/api/v2/templates/'+t.g.template)['active_version_id']==t.g.version,'CPU drift')
            for step in (['setup','hold','close'] if mode=='run' else [mode]):
                t.exercise(s,step)


if __name__=='__main__':
    main(sys.argv[1])
