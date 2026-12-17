"""Stage the private receiver on 01 only after backup readback. No live switch."""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
HOME = Path('/usr/local/lib/lab-paper-v2')
UNITS = Path('/etc/systemd/system')
NAS = Path('/mnt/nas/research-archive')
SERVICE = 'lab-paper-v2'
RUN = ['/usr/bin/setpriv', '--reuid=99', '--regid=99', '--clear-groups',
       '/usr/bin/python3', '-IB', str(HOME/'paper_v2_runtime.py')]


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def units():
    for mode, suffix, schedule in [('cycle', '', 'OnBootSec=3min\nOnUnitInactiveSec=60s'),
                                   ('audit', '-audit', 'OnCalendar=*-*-* 05:15:00\nPersistent=true')]:
        unit = SERVICE+suffix
        yield unit+'.service', f"""[Unit]
Description=R46 private paper archive {mode}
RequiresMountsFor={NAS}
[Service]
Type=oneshot
ExecStart={' '.join(RUN)} {mode}
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths={NAS}/manifests/lab-papers-v2
UMask=0077
TimeoutStartSec=2h
"""
        yield unit+'.timer', f"""[Unit]
Description=R46 private paper archive {mode}
[Timer]
{schedule}
AccuracySec=5s
[Install]
WantedBy=timers.target
"""


def backup_check():
    daily = runpy.run_path(str(HERE/'cloud_daily.py'))
    b = daily['b']
    b['check_nas']()
    dest = daily['dest']
    check(dest.resolve(strict=True) == dest, 'backup root changed')
    stamps = sorted(p for p in dest.iterdir() if re.fullmatch(r'\d{8}T\d{12}', p.name)
                    and not p.is_symlink() and (p/'manifest.aes').is_file())
    check(stamps, 'missing encrypted backup')
    folder = stamps[-1]
    created = dt.datetime.strptime(folder.name, b['STAMP']).replace(tzinfo=b['TZ'])
    age = (dt.datetime.now(b['TZ'])-created).total_seconds()
    check(0 <= age <= 30*3600, 'backup older than 30 hours or invalid time')
    key = daily['derive'](folder.name)
    meta = json.loads(b['decrypt'](key,folder/'manifest.aes'))
    check(meta['stamp'] == folder.name and meta['frozen'] is False, 'unexpected backup')
    check(b['decrypt'](key,folder/'db.aes').startswith(b'PGDMP'), 'invalid PG dump')
    for label in ('app','files'):
        with subprocess.Popen(['/usr/bin/tar','-tzf','-'],stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
            with proc.stdin:
                daily['cloud']['recover'](folder,key,label,meta[label],proc.stdin)
            check(proc.wait() == 0, 'tar verification failed')
    print('PASS encrypted daily backup readback, DB header, app and files', created.isoformat(), flush=True)


def install(path, content):
    check(path.parent.resolve(strict=True) == path.parent and path.parent.stat().st_uid == 0
          and not path.parent.stat().st_mode & 0o022, 'unsafe install directory')
    if not os.path.lexists(path):
        with path.open('xb') as f:
            f.write(content)
            os.fchmod(f.fileno(),0o644)
    check(path.resolve(strict=True) == path and path.is_file() and path.stat().st_uid == 0
          and not path.stat().st_mode & 0o022 and path.read_bytes() == content, 'target differs '+path.name)


def prepare():
    check(os.getuid() == 0 and os.uname().nodename == 'lab-control-01','expected root on 01')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    os.umask(0o077)
    for unit in ['lab-paper-receiver','lab-paper-receiver-audit','research-archive-backup']:
        subprocess.run(['systemctl','is-active','--quiet',unit+'.timer'],check=True)
        check(subprocess.check_output(['systemctl','show','-p','Result','--value',unit+'.service']).strip()
              == b'success', 'unhealthy existing job')
    for timer in [SERVICE+'.timer',SERVICE+'-audit.timer']:
        check(subprocess.run(['systemctl','is-active','--quiet',timer]).returncode != 0, 'already active')
    with open('/run/lock/lab-cloud-backup.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        backup_check()
    for d in (HOME, HOME/'paper_archive'):
        if not os.path.lexists(d):
            d.mkdir()
            d.chmod(0o755)
        check(d.resolve(strict=True)==d and d.is_dir() and d.stat().st_uid==0
              and not d.stat().st_mode & 0o022, 'unsafe program path')
    for src, name in runpy.run_path(str(HERE/'paper_v2_probe.py'))['runtime']():
        install(HOME/name,src.read_bytes())
    subprocess.run([*RUN,'prepare'],cwd='/',check=True)
    for name, body in units():
        install(UNITS/name,body.encode())
    subprocess.run(['systemd-analyze','verify',*[str(UNITS/name) for name,_ in units()]],check=True)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    print('PASS 01 R46 NAS rehearsal and inactive units. No cutover or new timers enabled.')


if __name__ == '__main__':
    if sys.argv[1:] == ['--prepare']:
        prepare()
    elif sys.argv[1:] == ['--check']:
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in units():
                (Path(tmp)/name).write_text(body)
            subprocess.run(['systemd-analyze','verify',*[str(Path(tmp)/n) for n,_ in units()]],check=True)
            print('PASS unit syntax only')
    else:
        raise SystemExit('select --check or --prepare')
