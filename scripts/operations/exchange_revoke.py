"""Coordinator runbook for one Cloud exchange grant. Never roll back a revoked credential."""
import fcntl
import json
import os
import tempfile
import time
from pathlib import Path


class Conflict(RuntimeError):
    """An operator must reconcile a changed binding before proceeding."""


def require(ok):
    if not ok:
        raise Conflict('exchange identity or generation changed; manual review required')


def persist(path, record):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(json.dumps(record).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def revoke(state, generation, mount_id, ctl, occ, publish_disabled, confirm_disabled,
           delays=(0.25, 1, 3), sleep=time.sleep):
    """Adapters must bound their I/O and pin the target. Re-run with the same grant to resume."""
    state = Path(state)
    path = state / ('cloud-revoke-%d.json' % generation)
    with (state / '.cloud-revoke.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        def load():
            return json.loads((state/'plan.json').read_text())
        plan = load()
        sid = plan['storage_id']
        user = plan['binding']['nc_uid']
        host = plan['nextcloud']['host']
        require(plan['binding']['storage_id']==sid and plan['nextcloud']['root']=='/'+sid
                and generation>0 and str(mount_id).isdigit() and int(mount_id)>0)
        grant = [sid, user, host, generation, str(mount_id)]
        job = json.loads(path.read_text()) if path.exists() else dict(grant=grant, phase='pending', attempts=0)
        require(job['grant']==grant)
        def record(phase):
            job.update(phase=phase)
            persist(path, job)
        def current():
            p = load()
            require([p['storage_id'],p['binding']['nc_uid'],p['nextcloud']['host']]==grant[:3]
                    and p['binding']['storage_id']==sid and p['nextcloud']['root']=='/'+sid)
            require((p['mode'], p['generation'], p['enabled']) in
                    [('active',generation,True),('revoked',generation+1,False)])
            return p
        def present():
            mounts = json.loads(occ(['files_external:list','--output=json']).stdout)
            require(isinstance(mounts,list))
            found = False
            for m in mounts:
                named = m['mount_point'].strip('/')=='我的实验文件'
                users = m.get('applicable_users') or []
                if str(m['mount_id'])!=str(mount_id):
                    require(not (named and (not users or user in users)))
                    continue
                cfg=m['configuration']
                require(not found and named and users==[user] and not m.get('applicable_groups')
                        and cfg['host']==host and cfg['root']=='/'+sid and 'DAV' in m['storage'])
                found=True
            return found
        current()
        record('pending')
        for delay in (0,*delays):
            if delay:
                sleep(delay)
            job['attempts']+=1
            try:
                if current()['mode']=='active':
                    ctl.revoke_state(state)
                require(current()['mode']=='revoked')
                auth=json.loads((state/'auth.json').read_text())
                require(auth['enabled'] is False and auth['generation']==generation+1
                        and auth['storage_id']==sid and auth['nc_uid']==user)
                publish_disabled(auth)
                if not confirm_disabled():
                    raise RuntimeError('disabled credential not confirmed')
                record('disabled')
                if present():
                    require(current()['mode']=='revoked')
                    occ(['files_external:delete',str(mount_id),'--yes'])
                if present() or not confirm_disabled():
                    raise RuntimeError('recheck incomplete')
                require(current()['mode']=='revoked')
                record('complete')
                return job
            except Conflict:
                record('conflict')
                raise
            except Exception:
                record('retry')
        record('attention')
        raise RuntimeError('Cloud revocation incomplete; inspect journal and resume same grant') from None
