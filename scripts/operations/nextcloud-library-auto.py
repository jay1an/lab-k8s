"""Control-node deployment of the reviewed W1 publisher. Never change archive or external mounts."""
import argparse
import contextlib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

SCRIPT = Path(__file__).resolve()
HOME = Path('/usr/local/lib/lab-library-r45')
BASE = Path('/var/lib/lab-library-auto-r45')
STATE = BASE/'publisher-r45'
NAS = Path('/mnt/nas')
DATA = NAS/'research-archive/nextcloud-data'
STAGE = NAS/'.lab-library-stage-r45'
LIBS = ('datasets', 'models')
STUDENT = hashlib.sha256(b'1_0_/lab-students').hexdigest()
ADMIN = 'lab-library-admins'
WORKER_UID = 99
UNIT = 'lab-library-r45'
UNITS = Path('/etc/systemd/system')
PYTHON = '/usr/bin/python3'
OCC = ['/usr/bin/docker','exec','-u','99','ra-app','php','/var/www/html/occ']
SERVICE = f"""[Unit]
Description=Nextcloud public library publication
After=network-online.target docker.service
RequiresMountsFor=/mnt/nas

[Service]
Type=oneshot
ExecStart={PYTHON} -IB {HOME}/operator.py --cycle
TimeoutStartSec=6h
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes
NoNewPrivileges=yes
UMask=0077
"""
TIMER = """[Unit]
Description=Check Nextcloud library submissions

[Timer]
OnBootSec=45s
OnUnitInactiveSec=30s
AccuracySec=2s
[Install]
WantedBy=timers.target
"""


class Stop(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Stop(reason)


def run(*args, timeout=80, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, **kwargs)
    require(result.returncode == 0, 'Command failed: '+Path(args[0]).name+' '+
            (args[len(OCC)] if list(args[:len(OCC)]) == OCC else args[1]))
    return result.stdout.strip()


def occ(*args):
    return json.loads(run(*OCC,*args,'--output=json'))


def real(path):
    require(path.resolve(strict=True)==path and path.is_dir(), 'Expected real directory')


def eligible():
    groups = occ('group:list','--limit=1000')
    allowed = set(groups[STUDENT]) | set(groups[ADMIN])
    result = []
    for uid in sorted(allowed):
        require(re.fullmatch('[0-9a-f]{64}',uid), 'Unexpected mapped UID')
        user = occ('user:info',uid)
        require(user['user_id']==uid and user['backend']=='user_oidc', 'Unexpected identity')
        if user['enabled'] and (set(user['groups']) == {STUDENT} or
                                {ADMIN,'admin'} <= set(user['groups'])):
            result.append(uid)
    return result


def preflight():
    mounts = json.loads(run('/usr/bin/docker','inspect','-f','{{json .Mounts}}','ra-app'))
    current = {m['Destination']:(m['Source'],m['RW']) for m in mounts}
    require(current.get('/archive-store') == (str(DATA.parent),True), 'Unexpected data bind')
    require(run(*OCC,'config:system:get','datadirectory')=='/archive-store/nextcloud-data',
            'Unexpected Nextcloud storage')
    require(not occ('status')['maintenance'], 'Nextcloud maintenance')
    require(not occ('encryption:status')['enabled'], 'Server-side encryption enabled')
    real(DATA)
    external = occ('files_external:list')
    for name in LIBS:
        path = NAS/name
        real(path)
        require(run('/usr/bin/findmnt','-T',str(path),'-no','SOURCE,FSTYPE').split()
                == ['192.168.1.201:/nas','nfs4'] and path.stat().st_dev == NAS.stat().st_dev == DATA.stat().st_dev,
                'NFS source changed')
        require(current.get('/'+name)==(str(path),False), 'Expected read-only bind')
        rows = [m for m in external if m['mount_point'].strip('/')==name]
        require(len(rows)==1,'Library mount missing')
        row = rows[0]
        require(row['configuration']['datadir']=='/'+name and row['options']['readonly'] is True
                and row['options']['enable_sharing'] is False and not row['applicable_users']
                and set(row['applicable_groups'])=={STUDENT,ADMIN},'Library scope changed')


def inbox(uid):
    return DATA/uid/'files'/'Library Uploads'


def check_tree(users, fresh):
    for uid in users:
        path = inbox(uid)
        real(path.parent)
        if fresh:
            require(not os.path.lexists(path), 'Existing Library Uploads, refusing automatic enrollment')
        else:
            for part in (path, path/'results', *(path/n for n in LIBS)):
                real(part)


def direct_jobs(users, publisher, queue):
    for part in (queue, queue/'jobs', queue/'chunks', queue/'files'):
        real(part)
        require(part.stat().st_uid == WORKER_UID and not part.stat().st_mode & 0o077,
                'Private staging permission drift')
    if not users:
        return
    empty = STATE/'no-personal-files'
    empty.mkdir(mode=0o700,exist_ok=True)
    real(empty)
    require(not any(empty.iterdir()), 'Direct queue input must be empty')
    job = publisher(empty,NAS,STAGE,STATE/'direct',users,
                    staged_jobs_root=queue/'jobs',staged_files_root=queue/'files',
                    refresh_command=['/usr/bin/touch',str(STATE/'refresh')], settle_seconds=0)
    with contextlib.redirect_stdout(io.StringIO()):
        result = job.process()
    require(not result['refresh_failed'], 'Refresh signal failed')
    print('Direct queue published',result.get('jobs_published',0),'errors',result.get('jobs_error',0),flush=True)


def worker(users, init, publisher):
    require(os.geteuid() == WORKER_UID and os.getegid()==99, 'Worker must use UID/GID 99')
    if init:
        check_tree(users, True)
        STAGE.mkdir(mode=0o700)
        for uid in users:
            path = inbox(uid)
            path.mkdir(mode=0o750)
            for name in (*LIBS,'results'):
                (path/name).mkdir(mode=0o750)
        return
    real(STAGE)
    require(STAGE.stat().st_uid==WORKER_UID and STAGE.stat().st_mode & 0o077 == 0, 'Staging permissions changed')
    plugin = HOME/'direct-publisher.py'
    if plugin.is_file() and (HOME/'direct-enabled').is_file():
        try:
            direct_jobs(users,runpy.run_path(str(plugin))['Publisher'],DATA/'.lab-library-direct-r45')
        except Exception as exc:
            print('Direct queue failed:',type(exc).__name__,file=sys.stderr,flush=True)
            (STATE/'direct-error').touch()
        else:
            (STATE/'direct-error').unlink(missing_ok=True)
    if (HOME/'direct-only').is_file():
        require(plugin.is_file() and (HOME/'direct-enabled').is_file(), 'Direct publisher unavailable')
        return
    ready = []
    for uid in users:
        try:
            check_tree([uid], False)
        except (OSError, Stop):
            print('Skipped an incomplete or renamed inbox.', file=sys.stderr)
        else:
            ready.append(uid)
    users = ready
    if not users:
        return
    marker = STATE/'refresh'
    job = publisher(DATA, NAS, STAGE, STATE, users,
                    refresh_command=['/usr/bin/touch',str(marker)], settle_seconds=8)
    with contextlib.redirect_stdout(io.StringIO()):
        # First pass only records source metadata in this new process.
        job.process()
        if job._seen:
            time.sleep(8)
            result = job.process()
            require(not result['error'] and not result['refresh_failed'], 'Publication needs retry')


def refresh(users, init):
    marker = STATE/'refresh'
    if not init and not marker.exists():
        return
    for uid in users:
        # Only scan the two mounts and dedicated personal inbox, never historical folders.
        names = list(LIBS) if not init else []
        if not (HOME/'direct-only').exists() and (init or (inbox(uid).is_dir() and inbox(uid).resolve() == inbox(uid))):
            names.append('Library Uploads')
        for name in names:
            run(*OCC,'files:scan','--path='+uid+'/files/'+name,timeout=1800)
    if users and not init:
        marker.unlink(missing_ok=True)


def cycle(init=False):
    preflight()
    enrolled = json.loads((BASE/'r45-members.json').read_text())
    require(all(re.fullmatch('[0-9a-f]{64}',x) for x in enrolled),'Invalid enrollment')
    current = eligible()
    users = current if (HOME/'direct-only').is_file() else sorted(set(enrolled) & set(current))
    require(not init or users==enrolled, 'Membership changed')
    child = subprocess.run([PYTHON,'-IB',str(HOME/'operator.py'),'--init-child' if init else '--child'],
                           input=json.dumps(users), text=True, user=99, group=99, extra_groups=[],
                           cwd='/',env={'PATH':'/usr/bin:/bin'})
    require(child.returncode==0,'Publisher child stopped')
    refresh(users,init)
    if (HOME/'direct-enabled').is_file():
        require(not (STATE/'direct-error').exists(), 'Direct queue check failed')


def install():
    preflight()
    users = eligible()
    groups = occ('group:list','--limit=1000')
    require(len(users)==4 and len(groups[STUDENT])==3 and len(groups[ADMIN])==1 and
            set(groups[STUDENT]+groups[ADMIN]) == set(users),
            'Expected three students and one library administrator')
    check_tree(users,True)
    targets = [HOME,BASE,STATE,STAGE,BASE/'r45-members.json',UNITS/(UNIT+'.service'),UNITS/(UNIT+'.timer')]
    require(not any(os.path.lexists(t) for t in targets),'Installation exists, refusing replacement')
    BASE.mkdir(mode=0o711)
    BASE.chmod(0o711)
    real(BASE)
    require(BASE.stat().st_uid==0 and not BASE.stat().st_mode & 0o022, 'Untrusted state parent')
    # Private root-only records; traversal permits UID 99 to reach only its own state directory.
    require(BASE.stat().st_mode & 1, 'State parent not traversable by publisher')
    HOME.mkdir(mode=0o755)
    HOME.chmod(0o755)
    for src,name in ((SCRIPT,'operator.py'),(SCRIPT.parents[2]/'deploy/platform/nextcloud/library/publisher.py','publisher.py')):
        dst = HOME/name
        dst.write_bytes(src.read_bytes())
        dst.chmod(0o644)
    STATE.mkdir(mode=0o700)
    os.chown(STATE,99,99)
    (BASE/'r45-members.json').write_text(json.dumps(users))
    cycle(True)
    for suffix,text in (('.service',SERVICE),('.timer',TIMER)):
        unit = UNITS/(UNIT+suffix)
        unit.write_text(text)
        unit.chmod(0o644)
    run('/usr/bin/systemctl','daemon-reload')
    run('/usr/bin/systemctl','start',UNIT+'.service',timeout=300)
    run('/usr/bin/systemctl','enable','--now',UNIT+'.timer')
    require(run('/usr/bin/systemctl','is-active',UNIT+'.timer')=='active','Timer inactive')
    print('PASS: 4 dedicated upload folders, first cycle succeeded, timer active')


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group()
    for option in ('apply','stop','cycle','init-child','child'):
        mode.add_argument('--'+option,action='store_const',const=option,dest='mode')
    action = args.parse_args().mode
    os.umask(0o077)
    if action in ('child','init-child'):
        publisher = runpy.run_path(str(HOME/'publisher.py'))['Publisher']
        worker(json.load(sys.stdin),action=='init-child',publisher)
        return
    require(os.geteuid()==0,'Run via sudo on control node')
    if action=='cycle':
        cycle()
        return
    with open('/run/lock/lab-candidate-a1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if action=='stop':
            run('/usr/bin/systemctl','disable','--now',UNIT+'.timer')
            run('/usr/bin/systemctl','stop',UNIT+'.service')
            print('Stopped publication. Existing files retained.')
        elif action=='apply':
            install()
        else:
            preflight()
            print('Eligible users',len(eligible()),'No changes.')


if __name__=='__main__':
    try:
        main()
    except Stop as e:
        raise SystemExit(str(e)) from None
    except Exception as e:
        tb=e.__traceback__
        while tb.tb_next:
            tb=tb.tb_next
        raise SystemExit(type(e).__name__+' at '+Path(tb.tb_frame.f_code.co_filename).name+' line '+str(tb.tb_lineno)) from None
