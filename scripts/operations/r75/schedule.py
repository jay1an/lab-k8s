"""Install or remove only the current user's workspace counter schedule on 01."""
import argparse
import fcntl
import io
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import zipfile

if __package__:
    from .traffic import DATABASE
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from traffic import DATABASE

DIR = DATABASE.parent
SCRIPT = DIR / 'traffic.py'
ACTIONS = ('refresh', 'enable', 'disable')
TAG = '# lab-workspace-traffic-v1'
ENTRY = '* * * * * /usr/bin/python3 -IB ' + str(SCRIPT) + ' ' + TAG


def read_cron():
    result = subprocess.run(['/usr/bin/crontab', '-l'], capture_output=True, env=dict(os.environ, LC_ALL='C'))
    if result.returncode == 1 and result.stderr.startswith(b'no crontab for '):
        return b''
    if result.returncode or result.stderr:
        raise RuntimeError('cannot verify existing crontab')
    return result.stdout


def updated(original, enable):
    entry = ENTRY.encode() + b'\n'
    tagged = [line for line in original.splitlines(keepends=True) if TAG.encode() in line]
    if tagged not in ([], [entry]) or (original and not original.endswith(b'\n')):
        raise ValueError('unexpected schedule, leaving crontab unchanged')
    if enable:
        return original if tagged else original + entry
    return original.replace(entry, b'')


def sampler_bytes():
    """Keep a single atomic switch and the existing schedule path."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        for name in ('traffic.py', 'mounted.py', 'disk_projection.py'):
            entry = '__main__.py' if name == 'traffic.py' else name
            archive.writestr(zipfile.ZipInfo(entry), Path(__file__).with_name(name).read_bytes())
    return data.getvalue()


def deploy_sampler(schedule, *, require_installed):
    """Exercise the candidate and its database writes before replacing a working collector."""
    if SCRIPT.is_symlink() or (SCRIPT.exists() and not SCRIPT.is_file()):
        raise RuntimeError('unexpected sampler path')
    before = SCRIPT.read_bytes() if SCRIPT.exists() else None
    if require_installed and (before is None or updated(schedule, True) != schedule):
        raise RuntimeError('refresh requires an installed sampler and schedule')
    with tempfile.TemporaryDirectory(prefix='.trial-', dir=DIR) as directory:
        candidate = Path(directory) / 'traffic.py'
        source = sampler_bytes()
        candidate.write_bytes(source)
        subprocess.run(['/usr/bin/python3', '-IB', candidate, '--check'], check=True, timeout=50)
        if read_cron() != schedule:
            raise RuntimeError('schedule changed, keeping installed sampler')
        if SCRIPT.is_symlink() or (SCRIPT.read_bytes() if SCRIPT.exists() else None) != before:
            raise RuntimeError('sampler changed during verification')
        if candidate.read_bytes() != source:
            raise RuntimeError('candidate changed during verification')
        if source != before:
            os.replace(candidate, SCRIPT)


def install(action):
    if action not in ACTIONS:
        raise ValueError('unknown schedule action')
    if (socket.gethostname().split('.')[0] != 'lab-control-01' or os.getuid() == 0
            or str(Path.home()) != '/home/jay1an' or DIR.resolve() != DIR):
        raise ValueError('expected unprivileged 01 operator')
    os.umask(0o077)
    DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    if DIR.stat().st_mode & 0o077 or DIR.stat().st_uid != os.getuid():
        raise ValueError('private directory required')
    with (DIR / 'schedule.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = read_cron()
        new = updated(old, action != 'disable')
        if action != 'disable':
            deploy_sampler(old, require_installed=action == 'refresh')
        if read_cron() != old:
            raise RuntimeError('schedule changed, stopped')
        if new != old:
            subprocess.run(['/usr/bin/crontab', '-'], input=new, check=True)
        if read_cron() != new:
            raise RuntimeError('schedule readback failed')
        print('PASS current-user traffic schedule', action)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=ACTIONS)
    install(parser.parse_args().action)
