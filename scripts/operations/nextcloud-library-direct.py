"""Operator deployment of the Nextcloud upload pages alongside the existing uploader."""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import tarfile
import tempfile
import time

here = Path(__file__).resolve().parent
auto = runpy.run_path(str(here/'nextcloud-library-auto.py'))
cloud = runpy.run_path(str(here/'nextcloud-https.py'))
lib = here.parents[1]/'deploy/platform/nextcloud/library'
home, state = auto['HOME'], auto['STATE']
old = home/'operator.py'
backup = home/'operator-before-direct.py'
direct = home/'direct-publisher.py'
flag = home/'direct-enabled'
name = 'lab_library'
target = '/var/www/html/custom_apps/lab_library'
queue = '/archive-store/nextcloud-data/.lab-library-direct-r45'
timer = auto['UNIT']+'.timer'
service = auto['UNIT']+'.service'
run, require = auto['run'], auto['require']
old_digest = '184002dce33d817cc59bc0144d0664530189bd542f0fa5527bc1d6027418f8cc'


def system(*args):
    return run('/usr/bin/systemctl',*args)


def archive():
    data = io.BytesIO()
    with tarfile.open(fileobj=data,mode='w:gz') as tar:
        for path in sorted((lib/'app').rglob('*')):
            require(not path.is_symlink(),'Unexpected app symlink')
            if path.is_file() and path.suffix in ('.php','.js','.css','.svg','.xml'):
                tar.add(path,arcname=str(path.relative_to(lib/'app')),recursive=False)
    return data.getvalue()


def write(path, content):
    with tempfile.NamedTemporaryFile(dir=home, delete=False) as out:
        out.write(content)
        out.flush()
        os.fsync(out.fileno())
    os.chmod(out.name,0o644)
    os.replace(out.name,path)


def verify():
    require(cloud['occ']('app:getpath',name)==target,'Unexpected app location')
    require(name in auto['occ']('app:list')['enabled'],'App not enabled')
    for key,value in settings().items():
        require(cloud['occ']('config:app:get',name,key)==value,'App configuration mismatch')
    require(flag.is_file() and direct.is_file() and backup.is_file(),'Worker not staged')
    require(system('is-active',timer)=='active','Publisher timer inactive')
    cloud['link']['healthy']()
    require(cloud['link']['probe']('normal')[3],'IdP verification failed')
    print('PASS: direct upload enabled, legacy upload folders retained. Verify with OIDC.')


def settings():
    return {'staging_root':queue,'student_group':auto['STUDENT'],'admin_group':auto['ADMIN'],
            'chunk_size':'5242880'}


def restore():
    require(not (home/'direct-only').exists(),'Roll back retirement first')
    require(backup.is_file() and hashlib.sha256(backup.read_bytes()).hexdigest()==old_digest,
            'No verified operator backup')
    if name in auto['occ']('app:list')['enabled']:
        cloud['occ']('app:disable',name)
    flag.unlink(missing_ok=True)
    write(old,backup.read_bytes())
    print('Previous uploader restored. App files and private queue retained.')


def activate():
    cloud['incoming'](['sh','-ec','''umask 077
cd /var/www/html/custom_apps
test ! -e lab_library && test ! -L lab_library
test ! -e "$1" && test ! -L "$1"
tmp=$(mktemp -d .library.XXXXXXXX)
tar -xzf - -C "$tmp"
test -f "$tmp/appinfo/info.xml"
mkdir -m 700 "$1" "$1/jobs" "$1/files" "$1/chunks"
chmod -R u+rwX,go+rX "$tmp"
mv -T "$tmp" lab_library
''','stage',queue],archive())
    os.link(old,backup)
    try:
        write(direct,(lib/'publisher.py').read_bytes())
        write(old,(here/'nextcloud-library-auto.py').read_bytes())
        flag.touch(exist_ok=False)
        run('/usr/bin/systemctl','start',service,timeout=300)
        require(not (state/'direct-error').exists(),'Direct queue check failed')
        for key,value in settings().items():
            cloud['occ']('config:app:set',name,key,'--value='+value)
        cloud['occ']('app:enable',name)
    except BaseException:
        restore()
        raise


def main(mode):
    require(os.getuid()==0,'Run with sudo on control node')
    os.umask(0o077)
    if mode=='rollback':
        restore()
        return
    auto['preflight']()
    require(system('is-active',timer)=='active','Expected active timer')
    if flag.exists():
        verify()
        return
    require(home.stat().st_uid==0 and not home.stat().st_mode & 0o022 and not home.is_symlink(),
            'Unexpected installation path')
    require(hashlib.sha256(old.read_bytes()).hexdigest()==old_digest,'Installed operator changed')
    apps=auto['occ']('app:list')
    require(name not in apps['enabled'] and name not in apps['disabled'] and
            not backup.exists() and not direct.exists(),'Existing app or backup; inspect before retry')
    enrolled=json.loads((auto['BASE']/'r45-members.json').read_text())
    require(set(enrolled)==set(auto['eligible']()),'Enrollment changed')
    print('Plan: two direct upload pages, private staging and existing timer. No archive changes.')
    if mode!='apply':
        return
    system('stop',timer)
    try:
        for _ in range(60):
            if system('show',service,'-p','ActiveState','--value')=='inactive':
                break
            time.sleep(1)
        else:
            raise auto['Stop']('Publisher busy, no changes')
        activate()
    finally:
        system('start',timer)
    try:
        verify()
    except BaseException:
        restore()
        raise


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    group=args.add_mutually_exclusive_group()
    for key in ('apply','rollback'):
        group.add_argument('--'+key,action='store_const',const=key,dest='mode')
    try:
        with open('/run/lock/lab-candidate-a1.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            main(args.parse_args().mode)
    except (auto['Stop'],RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit('Direct stage stopped: '+type(exc).__name__) from None
