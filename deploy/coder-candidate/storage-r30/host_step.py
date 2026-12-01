#!/usr/bin/env python3
"""Import two control images and install only the reviewed observer services."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
import urllib.error
import urllib.request


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def root_json(path):
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=0 or s.st_mode & 0o077:
        raise ValueError('existing executor metadata is not a root-private regular file')
    return json.loads(path.read_text())


def kernel_preflight(bundle,raw,executor):
    mount=json.loads(subprocess.check_output(['findmnt','-J','-T','/data','-o','TARGET,SOURCE,FSTYPE,UUID,OPTIONS'],text=True,timeout=10))['filesystems'][0]
    if (mount['target']!='/data' or mount['source']!=executor['device'] or mount['fstype']!='ext4'
            or mount.get('uuid')!=raw['storage']['filesystem_uuid'] or 'prjquota' not in mount['options'].split(',')):
        raise ValueError('existing data mount does not match the registered quota backend')
    helper=Path(executor['helper']).resolve(strict=True)
    hs=helper.stat()
    if hs.st_uid!=0 or hs.st_mode & 0o022 or not hs.st_mode & 0o111:
        raise ValueError('quota helper is not the existing trusted executable')
    def query(*args):
        result=subprocess.run([str(helper),*args],capture_output=True,text=True,timeout=10)
        if result.returncode:
            raise ValueError('existing kernel quota read failed; no limit was changed')
        return json.loads(result.stdout)
    state=query('state',executor['device'])
    if state.get('accounting') is not True or state.get('enforcement') is not True:
        raise ValueError('existing project quota accounting/enforcement is not active')
    registry=root_json(Path(raw['stateDir'])/'provisioning.json')
    targets=json.loads((bundle/'private/homes.json').read_text())['homes']
    checked=0
    for home in targets:
        if home['backend_kind']!='nfs':
            continue
        user=registry.get('users',{}).get(home['owner_id'])
        if (not user or user.get('project_id')!=home['project_id']
                or (user.get('binding') or {}).get('volume')!=home['volume'] or user.get('state')!='READY'):
            raise ValueError('legacy Home target does not match the existing executor registry')
        quota=query('get',executor['device'],str(home['project_id']))
        if quota.get('blocks',-1)*1024!=home['hard_limit_bytes'] or type(quota.get('bytesUsed')) is not int:
            raise ValueError('kernel quota does not match the current Home capacity')
        checked+=1
    if checked!=1:
        raise ValueError('unexpected legacy quota target set')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle',type=Path,required=True)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    bundle=args.bundle.resolve(strict=True)
    if socket.gethostname().split('.')[0]!='lab-control-01':
        raise ValueError('this bundle is only for the control node')
    ref=(bundle/'SOURCE_REF').read_text().strip()
    if not re.fullmatch('[a-f0-9]{40}',ref):
        raise ValueError('invalid frozen source reference')
    importer=module('r30_import',bundle/'tools/host_import.py')
    installer=module('r30_install',bundle/'tools/observer-operator/install_observer.py')
    rows=importer.inspect(bundle,'control')
    if any(row['source_ref']!=ref for row in rows):
        raise ValueError('image/source references disagree')
    ready=json.loads((bundle/'checks/observer-control-ready.json').read_text())
    if ready.get('identity_read_only') is not True:
        raise ValueError('the dedicated read-only observer identity is not ready')
    inputs=bundle/'private/observer-input'
    installer.validate_inputs(inputs,{})
    if not args.execute:
        print(json.dumps({'prepared':True,'count':2,'host_changed':False,'root_config_preflight_pending':True}))
        return
    if os.geteuid()!=0:
        raise ValueError('execute this host step with sudo in the operator terminal')
    raw=root_json(Path('/etc/lab-storage/executor.json'))
    executor=installer.load_executor(Path('/etc/lab-storage/executor.json'))
    plan=installer.plan(bundle,inputs,executor)
    installer.preflight(plan)
    for name in ('lab-storage-observer-nfs.service.tmpl','lab-storage-observer-longhorn.service.tmpl'):
        if not (bundle/'tools/observer-operator/units'/name).is_file():
            raise ValueError('a required observer service template is missing')
    dropin=Path('/etc/systemd/system/lab-storage-observer-longhorn.service.d/10-runtime-paths.conf')
    runtime='[Service]\nEnvironment=HOME=/tmp\nEnvironment=PYTHONDONTWRITEBYTECODE=1\n'
    if dropin.exists() and dropin.read_text()!=runtime:
        raise ValueError('observer runtime paths already have a different configuration')
    kernel_preflight(bundle,raw,executor)
    # Private inputs have explicit 0600 modes. Public code ancestors must remain traversable
    # even when the operator's shell has umask 077.
    old_umask=os.umask(0o022)
    try:
        subprocess.run([sys.executable,str(bundle/'tools/host_import.py'),'--bundle',str(bundle),
                        '--role','control','--execute'],check=True,timeout=1300)
        # kubectl uses a per-service writable cache instead of an inaccessible home directory.
        dropin.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
        dropin.write_text(runtime)
        dropin.chmod(0o644)
        installer.install(bundle,inputs,executor)
    finally:
        os.umask(old_umask)
    env=dict(line.split('=',1) for line in (inputs/'observer.env').read_text().splitlines() if line and not line.startswith('#'))
    waiting=True
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open(env['LAB_STORAGE_SEND_URL'],timeout=3):
            pass
    except urllib.error.HTTPError as error:
        waiting=error.code!=405
    except OSError:
        pass
    result={'source_ref':ref,'imported':True,'count':2,'observer_installed':True,'observers_started_nonblocking':True,
            'waiting_for_api':waiting,'kernel_quota_checked':True,'services_updated':False,
            'workspace_restarted':False,'home_changed':False}
    marker=bundle/'checks/host-installed.json'
    marker.write_text(json.dumps(result,indent=2)+'\n')
    marker.chmod(0o644)
    print(json.dumps(result))


if __name__=='__main__':
    try:
        main()
    except Exception as error:
        raise SystemExit('R30 host step stopped: '+str(error))
