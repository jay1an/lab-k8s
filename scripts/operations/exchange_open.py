"""Single R44 test identity only. Keep the Cloud mount while its workspace is stopped."""
import fcntl
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_cloud_live import a,b,require,web
from exchange_cloud_live import external,occ,app,state,nc,web


def visible(expected):
    def inspect(s,user):
        require(user['id']==b['nc_uid'] and set(user['groups'])=={web['student']},'pilot role changed')
        s.headers['requesttoken']=s.get(web['nc']+'/csrftoken',timeout=15).json()['token']
        status,perms=web['props'](s,user['id'],external.MOUNT_NAME)
        print('Fresh OIDC session, Cloud folder',status,perms)
        require(status==expected and (status==404 or 'C' in (perms or '')),'unexpected folder access')
    require(nc['login'](a,1,web['nc']+'/apps/user_oidc/code',inspect) is not None,'login refused')


def present():
    return bool(external._named_for_user(external._global_mounts(occ),b['nc_uid']))


def close():
    if present():
        external.remove_mount(occ,state)
    elif external._pinned_scope(json.loads((state/'plan.json').read_text()),occ):
        external._scope_revoke(occ,json.loads((state/'plan.json').read_text()))
    require(not present() and not external._pinned_scope(json.loads((state/"plan.json").read_text()),occ),'check mount and scope')
    print('Pilot Cloud mount closed. Workspace and volume unchanged.')


def verify():
    result=external.verify_mount(occ,state)
    require(result['mount_present'] and result['user']==b['nc_uid'] and
            external._pinned_scope(json.loads((state/"plan.json").read_text()),occ),'unexpected mount')
    visible(207)
    print('PASS single-user Cloud mount, no group or sharing, workspace stopped')


def run(mode):
    from exchange_workspace import binding,prepare,login,preflight,read,version,api,cloud
    if mode=='--close':
        close()
        return
    binding()
    prepare()
    with login(a) as s:
        from exchange_rollout import cpu, marker, old
        current=api(s,'/api/v2/templates/'+old[cpu]['template_id'])['active_version_id']
        if current==old[cpu]['new_version']:
            preflight(s)
        else:
            require(current==json.loads(marker(cpu).read_text())['id'],'unknown active template')
        last=read(s)
        require(last['status']=='stopped','pilot running')
        require(last['template_version_id'] in (current,version['id']) and last['job']['status']=='succeeded','pilot version')
        usage=api(s,'/api/v2/lab/platform/me')['usage']
        require(all(usage[r][k]==0 for r in ('usage','reserved') for k in
                    ('cpu_millicores','memory_bytes','workspaces')),'pilot resources not released')
    if present() or mode=='--verify':
        verify()
        return
    cloud.probe()
    visible(404)
    require(not external._pinned_scope(json.loads((state/"plan.json").read_text()),occ),'unexpected scope')
    plan=json.loads((state/'plan.json').read_text())
    try:
        external._scope_allow(occ,plan)
        time.sleep(4)
        external.apply_mount(occ,state)
        verify()
    except BaseException:
        close()
        raise


if __name__=='__main__':
    from exchange_workspace import directory
    require(len(sys.argv)==2 and sys.argv[1] in ('--open','--verify','--close'),'choose --open, --verify or --close')
    with (directory/'mount.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(sys.argv[1])
