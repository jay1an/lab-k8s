"""Authenticated Cloud recovery media for 02 rehearsals.

The scheduled job's key belongs to root. A normal run makes a short-lived
export using the same dump, chunk, KDF and AEAD routines with a different
one-time master. An operator may instead open the latest daily backup with
the escrow passphrase. Never call finish/rotate or change the daily series.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
import getpass
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import secrets
import shutil
import subprocess
import sys
import tempfile
import warnings

from . import kube
from .kube import require

DAILY = runpy.run_path(str(kube.OPS / 'control02/cloud_daily.py'))
RELEASE = runpy.run_path(str(kube.OPS / 'control02/cloud_release.py'))
CLOUD = DAILY['cloud']
B = DAILY['b']
NAS = DAILY['nas']
ROOTS = DAILY['roots']
MIB = 1024 ** 2
LIMITS = {'app': 512 * MIB, 'files': 900 * MIB}
QUERY = ['psql', '-XAt', '-v', 'ON_ERROR_STOP=1', *DAILY['pg'], '-c', CLOUD['sql']]


@dataclass(frozen=True)
class Recovered:
    app: Path
    files: Path
    dump: bytes
    counts: list
    stamp: str


def space(*, live=True):
    require(B['run'](['findmnt', '-n', '-T', '/dev/shm', '-o', 'FSTYPE']).strip() == b'tmpfs'
            and shutil.disk_usage('/dev/shm').free > 6144 * MIB
            and not Path('/proc/swaps').read_text().splitlines()[1:], 'private unswapped RAM unavailable')
    B['check_nas']()
    if not live:
        return
    for root in ROOTS:
        path = NAS / root
        require(path.resolve(strict=True) == path and path.is_dir()
                and path.stat().st_dev == B['BASE'].stat().st_dev, 'Cloud storage changed')


def inventory():
    """Check only physical completeness of the latest scheduled set, never claim decryption."""
    base = DAILY['dest']
    require(base.resolve(strict=True) == base, 'Cloud backup folder changed')
    folder = max(p for p in base.iterdir() if re.fullmatch(r'\d{8}T\d{12}', p.name))
    stamp = datetime.strptime(folder.name, B['STAMP']).replace(tzinfo=B['TZ'])
    require(timedelta() <= datetime.now(B['TZ']) - stamp < timedelta(hours=30)
            and folder.resolve(strict=True) == folder, 'no recent daily Cloud media')
    files = {p.name for p in folder.iterdir()}
    names = {'db.aes', 'manifest.aes'}
    for label in LIMITS:
        count = len([p for p in files if p.startswith(label + '-')])
        require(0 < count <= 99999, 'missing scheduled archive')
        names.update(f'{label}-{n:05}.aes' for n in range(count))
    require(names == files and all(not p.is_symlink() and p.is_file() and p.stat().st_size > 28
                                   for p in folder.iterdir()), 'incomplete daily Cloud media')
    print('PASS daily Cloud file inventory only', folder.name, len(files), 'parts, not decrypted', flush=True)
    return folder


def capture(folder, stamp, key):
    """Same on-line inputs as the installed job. No account change or maintenance mode."""
    def counts():
        return CLOUD['counts'](kube.execute(kube.CLOUD_NS, 'cloud-0', 'db', *QUERY))

    before = counts()
    raw = kube.execute(kube.CLOUD_NS, 'cloud-0', 'db', 'sh', '-ec', DAILY['export_dump'],
                       'backup', *DAILY['pg'], timeout=150)
    dump = DAILY['verified_dump'](raw)
    require(before == counts() and dump.startswith(b'PGDMP') and len(dump) < 128 * MIB,
            'Cloud database busy or unexpected export')
    B['atomic'](folder / 'db.aes', B['encrypt'](key, 'db.aes', dump))
    commands = {
        'app': [*kube.BASE, '-n', kube.CLOUD_NS, 'exec', 'cloud-0', '-c', 'app', '--',
                'tar', '-czf', '-', '-C', '/var/www/html', '.'],
        'files': ['tar', '--one-file-system', '--acls', '--xattrs', '--numeric-owner',
                  '-czf', '-', '-C', str(NAS), *ROOTS],
    }
    meta = {'stamp': stamp, 'frozen': False, 'counts': before}
    for label, command in commands.items():
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            with proc.stdout:
                meta[label] = CLOUD['save'](folder, key, label, proc.stdout, limit=LIMITS[label])
            require(proc.wait() == 0, 'Cloud export failed: ' + label)
        print('Encrypted temporary Cloud input', label, meta[label][0], 'bytes', flush=True)
    require(before == counts(), 'Cloud database counts changed during export, retry in a quiet window')
    B['atomic'](folder / 'manifest.aes', B['encrypt'](key, 'manifest.aes', json.dumps(meta).encode()))


def recover(folder, tmp, stamp, key):
    meta = json.loads(B['decrypt'](key, folder / 'manifest.aes'))
    require(meta['stamp'] == stamp and meta['frozen'] is False, 'wrong Cloud manifest')
    dump = B['decrypt'](key, folder / 'db.aes')
    require(dump.startswith(b'PGDMP') and len(dump) < 128 * MIB, 'invalid restored Cloud dump')
    for label, limit in LIMITS.items():
        require(0 < meta[label][0] <= limit, 'large Cloud recovery requires a larger host')
        with (tmp / label).open('xb') as output:
            CLOUD['recover'](folder, key, label, meta[label], output)
    unpack = RELEASE['web']['unpack']
    unpack(tmp / 'app', tmp, {'_data'}, flat_app=True)
    files = tmp / 'store'
    files.mkdir(mode=0o700)
    total = unpack(tmp / 'files', files, set(ROOTS))
    require(total > 0 and all((files / root).is_dir() for root in ROOTS), 'missing Cloud data')
    app = tmp / '_data'
    config = app / 'config/zzzzzz-lab-runtime.config.php'
    require(not config.is_symlink() and config.read_text() == RELEASE['config'], 'Cloud configuration changed')
    print('PASS decrypted Cloud export and safe extraction', total, 'regular data files', flush=True)
    return Recovered(app, files, dump, meta['counts'], stamp)


def daily_key(stamp):
    """Open escrow in memory. Neither a password argument nor a key file is accepted."""
    require(sys.stdin.isatty(), 'daily recovery needs an interactive terminal for the escrow holder')
    packages = list(B['BASE'].glob('lab-keyset-*.enc'))
    require(len(packages) == 1 and re.fullmatch(r'lab-keyset-[a-f0-9]{16}\.enc', packages[0].name),
            'expected exactly one recovery package')
    package = packages[0]
    blob = B['read'](package, 256)
    escrow = runpy.run_path(str(kube.OPS / 'platform-backup/recovery.py'))
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        raw = escrow['unseal'](getpass.getpass('备份恢复口令（仅在本机输入） '), blob)
    require(package.name == 'lab-keyset-' + sha256(raw).hexdigest()[:16] + '.enc'
            and secrets.compare_digest(B['read'](B['PG_HOME'] / 'key', 32), raw[:32]),
            'recovery package does not match the platform backup')
    return CLOUD['derive'](raw[32:], 'live-' + stamp)


@contextmanager
def daily_copy():
    """A failed daily restore must never fall back to an export of today's live data."""
    space(live=False)
    folder = inventory()
    with tempfile.TemporaryDirectory(dir='/dev/shm', prefix='lab-recovery-') as path:
        restored = recover(folder, Path(path), folder.name, daily_key(folder.name))
        print('PASS decrypted scheduled Cloud backup', folder.name, flush=True)
        yield restored
    require(not Path(path).exists(), 'temporary Cloud tree still present')
    print('PASS local RAM files removed', flush=True)


@contextmanager
def temporary_copy():
    space()
    inventory()
    stamp = datetime.now(B['TZ']).strftime(B['STAMP'])
    key = CLOUD['derive'](secrets.token_bytes(32), 'live-' + stamp)
    with tempfile.TemporaryDirectory(dir='/dev/shm', prefix='lab-recovery-') as path:
        with tempfile.TemporaryDirectory(dir=B['BASE'], prefix='lab-cloud-exercise-') as nas:
            folder = Path(nas)
            B['directory'](folder)
            print('One-time Cloud export to NAS', stamp, flush=True)
            capture(folder, stamp, key)
            restored = recover(folder, Path(path), stamp, key)
        require(not folder.exists(), 'temporary Cloud archive still present')
        print('PASS temporary NAS copy removed', flush=True)
        yield restored
    require(not Path(path).exists(), 'temporary Cloud tree still present')
    print('PASS local RAM files removed', flush=True)
