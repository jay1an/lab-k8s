"""Install or remove only the current user's workspace counter schedule on 01."""
import argparse
import fcntl
import os
from pathlib import Path
import socket
import subprocess
import tempfile

if __package__:
    from .traffic import DATABASE
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from traffic import DATABASE

DIR = DATABASE.parent
SCRIPT = DIR / 'traffic.py'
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


def install(enable):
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
        new = updated(old, enable)
        if enable:
            with tempfile.NamedTemporaryFile(dir=DIR, delete=False) as tmp:
                tmp.write(Path(__file__).with_name('traffic.py').read_bytes())
            os.replace(tmp.name, SCRIPT)
            subprocess.run(['/usr/bin/python3', '-IB', SCRIPT], check=True, timeout=50)
        if read_cron() != old:
            raise RuntimeError('schedule changed, stopped')
        if new != old:
            subprocess.run(['/usr/bin/crontab', '-'], input=new, check=True)
        if read_cron() != new:
            raise RuntimeError('schedule readback failed')
        print('PASS current-user traffic schedule', 'enabled' if enable else 'disabled')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['enable', 'disable'])
    install(parser.parse_args().action == 'enable')
