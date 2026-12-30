"""Restore the checked Nextcloud application, data, PG16 and Redis on private RAM volumes."""
from hashlib import sha256
import io
import json
import runpy
import subprocess
import tarfile

from lab_health import papers

from . import exercise, kube, runtime, snapshot
from .kube import require
from .runtime import launch, write
from .snapshot import RELEASE

HTML = '/var/www/html'
STORE = '/archive-store'
REDIS = "exec redis-server --bind 127.0.0.1 --port 6379 --dir /tmp --save '' --appendonly no"
EXERCISE_CONFIG = b"""<?php
$CONFIG = [
    'trusted_proxies' => ['127.0.0.1'],
    'overwriteprotocol' => 'https',
    'allow_local_remote_servers' => true,
    'proxy' => '',
    'appstoreenabled' => false,
    'logfile' => '/tmp/nextcloud.log',
    'mail_smtphost' => '127.0.0.1',
];
"""
# One digest covers every regular file's name and content, without logging either.
TREE = '''set -eo pipefail
cd "$1"
find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum | sha256sum
'''


def extend(pod):
    for name, size in [('socket', 4), ('db', 512), ('html', 1200), ('store', 1150)]:
        pod['volumes'].append(exercise.memory(name, f'{size}Mi'))

    def mount(name, path, readonly=False):
        result = {'name': name, 'mountPath': path}
        if readonly:
            result['readOnly'] = True
        return result

    images = runtime.CLOUD_IMAGES
    cmd = '(\n' + RELEASE['restore'] + ')\nrm -f /trial/input\n' + RELEASE['db_start']
    runtime.sidecar(pod, 'db', images['db'], 70, cmd, memory=850,
                    mounts=[mount('db', '/trial'), mount('socket', '/trial/socket')])
    runtime.sidecar(pod, 'redis', images['redis'], 999, REDIS, memory=170)
    runtime.sidecar(pod, 'app', images['app'], 99, 'exec /usr/sbin/apache2 -DFOREGROUND -f /tmp/apache.conf',
                    memory=3200, scratch=128, mounts=[mount('socket', '/trial/socket', True),
                    mount('html', HTML), mount('store', STORE)])
    runtime.sidecar(pod, 'web', images['web'], 101, 'exec nginx -c /tmp/nginx.conf', memory=200)


def seed_database(ex, source):
    digest = sha256(source.dump).hexdigest()
    ex.execute('db', 'sh', '-ec', '''
        umask 077
        test ! -e /trial/input
        cat > /trial/input
        sum=$(sha256sum /trial/input)
        test "${sum%% *}" = "$1"
    ''', 'backup', digest, data=source.dump, timeout=90)
    launch(ex, 'db')
    launch(ex, 'redis')

    def available():
        ex.running()
        result = ex.execute('db', 'sh', '-ec', '''
            test ! -f /trial/input && pg_isready -h /trial/socket -U postgres >/dev/null && echo ready || :
        ''')
        return result.strip() == b'ready'

    kube.wait_for(available, 'Cloud database not restored', 90)
    check = snapshot.CLOUD['counts'](ex.execute('db', *snapshot.QUERY))
    require(check == source.counts, 'Cloud database totals changed')
    print('PASS restored PG16 table, account, storage, mount and file index counts', check, flush=True)


def copy_tree(ex, folder, target):
    """Only re-pack files that passed the archive path and link checks on 01."""
    expected = subprocess.check_output(['bash', '-c', TREE, 'tree', str(folder)],
                                       stderr=subprocess.DEVNULL, timeout=120)
    names = sorted(p.name for p in folder.iterdir())
    require(names and target in (HTML, STORE), 'empty or invalid RAM destination')
    ex.transfer('app', folder, target, names)
    actual = ex.execute('app', 'bash', '-c', TREE, 'tree', target, timeout=140)
    require(actual == expected and len(actual.strip().split()[0]) == 64, 'restored file hash mismatch')
    print('PASS byte comparison', target, flush=True)


def paper_worker(ex):
    """Exercise the ZIP program separately, with generated material and no live queue."""
    sources = runpy.run_path(str(kube.OPS / 'control02/paper_v2_probe.py'))['runtime']()
    programs = {name: path.read_bytes() for path, name in sources}
    digests = {name: sha256(data).hexdigest() for name, data in programs.items()}
    require(papers.validate_files(digests) == papers.receiver.NEW, 'paper worker version changed')
    stream = io.BytesIO()
    with tarfile.open(mode='w', fileobj=stream) as archive:
        for name, data in programs.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    ex.execute('app', 'sh', '-ec', 'mkdir /tmp/papers; tar -xf - -C /tmp/papers', data=stream.getvalue())
    result = ex.execute('app', '/usr/bin/python3', '-IB', '/tmp/papers/paper_v2_runtime.py', 'trial')
    require(b'PASS isolated receive, repeat, receipt, verification, ZIP and byte comparison' in result,
            'paper worker exercise failed')
    print('PASS isolated paper receipt, replay and ZIP byte comparison', flush=True)


def restore(ex, source, ca):
    paper_worker(ex)
    seed_database(ex, source)
    copy_tree(ex, source.app, HTML)
    copy_tree(ex, source.files, STORE)
    write(ex, 'app', 'recovery-02-ca.pem', ca)
    write(ex, 'app', 'apache.conf', RELEASE['apache'].encode())
    write(ex, 'web', 'nginx.conf', RELEASE['proxy'].replace('listen 8080;', 'listen 127.0.0.1:8080;').encode())
    ex.execute('app', 'sh', '-ec', '''
        umask 077
        cd /var/www/html
        test ! -e config/zzzzzzz-recovery.config.php
        cat > config/zzzzzzz-recovery.config.php
    ''', data=EXERCISE_CONFIG)
    # Keep the bundled system roots. Nextcloud refuses to rebuild its trusted
    # store when the default bundle is replaced with a single short certificate.
    ex.execute('app', 'php', HTML + '/occ', 'security:certificates:import', '/tmp/recovery-02-ca.pem')
    status = json.loads(ex.execute('app', 'php', HTML + '/occ', 'status', '--output=json'))
    require(status['installed'] and not status['maintenance'] and not status['needsDbUpgrade'],
            'restored Nextcloud is not available')
    print('PASS Nextcloud', status['versionstring'], 'CLI', flush=True)
    launch(ex, 'app', PGHOST='/trial/socket')
    launch(ex, 'web')
