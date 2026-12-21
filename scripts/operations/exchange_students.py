"""Enroll one verified current student without restarting their workspace."""
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_gate as gate
import exchange_pilot as pilot
from exchange_release import require, get, k, root


def select(username):
    require(username in ('r22a','r22b') and gate.selected_student is None,'unknown or duplicate selection')
    require(k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','cluster')
    a,=[a for a,roles in pilot.cloud['accounts']() if roles=={pilot.cloud['student']} and a['username']==username]
    require(a['uid']==a['gid']=={'r22a':31011,'r22b':31012}[username] and not a['is_admin'],'student identity')
    gate.selected_student=dict(a,posix=a['uid'])
    _,ns=gate.pilot()
    pilot.directory=root/'target'/('r50-'+username)
    pilot.path=pilot.directory/'binding.json'
    require(not pilot.directory.is_symlink(),'private path')
    return ns


def enroll(username,apply):
    os.umask(0o077)
    ns=select(username)
    pilot.binding(apply)
    if not apply:
        return
    import exchange_volume as vol
    for _ in range(55):
        if get('namespace',ns)['metadata']['annotations'].get('lab.example/exchange-storage-id')==vol.sid:
            break
        time.sleep(2)
    import exchange_init as init
    import exchange_ready as ready
    if vol.phase()=='pending' and not (pilot.directory/'verified.json').exists():
        vol.provision()
        init.run([])
    dep=ready.prepare(True)
    import exchange_dav_live as dav
    dav.publish(dep)
    dav.probe()
    import exchange_daily as daily
    daily.policy(json.loads((pilot.directory/'volume.json').read_text()),True)
    import exchange_cloud_live as cloud
    import exchange_open as mount
    cloud.install_ca()
    if not mount.present():
        mount.visible(404)
        plan=json.loads((ready.state/'plan.json').read_text())
        try:
            cloud.external._scope_allow(cloud.occ,plan)
            time.sleep(4)
            cloud.external.apply_mount(cloud.occ,ready.state)
            check(cloud,mount,ready)
        except BaseException:
            if mount.present():
                cloud.external.remove_mount(cloud.occ,ready.state)
            else:
                cloud.external._scope_revoke(cloud.occ,plan)
            raise
    else:
        check(cloud,mount,ready)
    print('PASS student',username,'Cloud mount and daily schedule')


def check(cloud,mount,ready):
    result=cloud.external.verify_mount(cloud.occ,ready.state)
    require(result['mount_present'] and result['user']==ready.b['nc_uid'],'mount mismatch')
    mount.visible(207)


if __name__=='__main__':
    require(len(sys.argv)==3 and sys.argv[2] in ('--check','--apply'),'student --check or --apply')
    enroll(sys.argv[1],sys.argv[2]=='--apply')
