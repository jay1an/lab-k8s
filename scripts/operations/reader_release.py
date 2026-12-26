"""Update only the existing Coder reader executable. No schedule changes."""

import argparse
import fcntl
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import operator_site
from operator_site import protected, require

FILES = (
    'coder_read_renew.py',
    'coder_maintenance.py',
    'coder_reader.py',
    'member_contract.py',
    'operator_site.py',
)
ORIGINAL = 'd675f5e926dc2849e254e844901aea49609d8286215e44601cff8c69ffa22fd0'
FOLDER = Path.home() / '.local/state/lab-coder-read'


def application(root=HERE):
    """A deterministic, standalone Python application with no checkout imports."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as bundle:
        for name in FILES:
            entry = '__main__.py' if name == 'coder_read_renew.py' else name
            bundle.writestr(zipfile.ZipInfo(entry), (root / name).read_bytes())
    return output.getvalue()


def digest(body):
    return hashlib.sha256(body).hexdigest()


def write(path, body):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        script = Path(tmp) / path.name
        with script.open('xb') as out:
            out.write(body)
            os.fchmod(out.fileno(), 0o700)
            out.flush()
            os.fsync(out.fileno())
        os.replace(script, path)


def test(script):
    result = subprocess.run(
        ['/usr/bin/python3', '-IB', script], capture_output=True, text=True, timeout=240
    )
    require(
        result.returncode == 0 and result.stdout.startswith(('skip expires=', 'Reader due, dry run')),
        'read-only reader verification failed',
    )
    print('PASS reader dry run', 'renewal due' if result.stdout.startswith('Reader') else 'still valid')


def update(expected, *, apply):
    from lab_health.coder_access import scheduled

    user = os.getuid()
    operator_site.load(HERE.parents[1]).check_binary()
    protected(FOLDER, user, directory=True)
    script = FOLDER / 'check.py'
    protected(script, user)
    protected(FOLDER / 'lock', user)
    table = subprocess.check_output(['/usr/bin/crontab', '-l'], text=True, timeout=10)
    require(scheduled(table, script), 'existing reader schedule changed')
    original = script.read_bytes()
    body = application()
    if body == original:
        test(script)
        return
    require(digest(original) == expected, 'installed reader differs from the reviewed source')
    with tempfile.TemporaryDirectory(dir=FOLDER) as tmp:
        candidate = Path(tmp) / 'check.py'
        write(candidate, body)
        test(candidate)
    print('Reader', digest(original), 'candidate', digest(body))
    if not apply:
        return
    with (FOLDER / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(script.read_bytes() == original and not (FOLDER / 'pending').exists(), 'reader changed')
        backup = FOLDER / ('check.before-' + expected)
        if not backup.exists():
            write(backup, original)
        protected(backup, user)
        require(backup.read_bytes() == original, 'reader backup changed')
        write(script, body)
        if script.read_bytes() != body:
            write(script, original)
            raise RuntimeError('reader installation verification failed')
    print('PASS updated existing reader application only')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--previous', default=ORIGINAL, help='reviewed digest of the installed application')
    options = parser.parse_args()
    update(options.previous, apply=options.apply)
