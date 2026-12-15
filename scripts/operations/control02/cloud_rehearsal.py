"""Online Nextcloud rehearsal on 01. No production writes or maintenance toggle."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import runpy
import secrets
import subprocess
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

b = runpy.run_path(str(Path(__file__).resolve().parents[1]/'platform-backup/backup.py'))
require, run = b['require'], b['run']
docker = '/usr/bin/docker'
archive = Path('/opt/research-archive')
chunk = 8 * 1024 * 1024
sql = """SELECT count(*) FROM pg_tables WHERE schemaname='public';
SELECT count(*) FROM public.oc_users;
SELECT count(*) FROM public.oc_storages;
SELECT count(*) FROM public.oc_mounts;
SELECT count(*) FROM public.oc_filecache;"""
auth = '-U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"'
source = [docker, 'exec', 'ra-db', 'sh', '-ec']


def derive(master, stamp):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=stamp.encode(),
                info=b'lab-cloud-rehearsal-v1').derive(master)


def save(folder, key, label, stream, limit=8 * 1024**3):
    digest = hashlib.sha256()
    size = 0
    for i, data in enumerate(iter(lambda: stream.read(chunk), b'')):
        size += len(data)
        require(size <= limit, 'archive exceeds rehearsal limit')
        digest.update(data)
        path = folder/f'{label}-{i:05}.aes'
        b['atomic'](path, b['encrypt'](key, path.name, data))
    require(size, 'empty archive')
    return [size, digest.hexdigest()]


def recover(folder, key, label, info, output):
    size = 0
    digest = hashlib.sha256()
    for path in sorted(folder.glob(label+'-*.aes')):
        block = b['decrypt'](key, path)
        output.write(block)
        digest.update(block)
        size += len(block)
    require([size, digest.hexdigest()] == info, 'NAS contents changed')


def tar_check(folder, key, info):
    with subprocess.Popen(['/usr/bin/tar', '-tzf', '-'], stdin=subprocess.PIPE,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        with proc.stdin:
            recover(folder, key, 'app', info, proc.stdin)
        require(proc.wait() == 0, 'tar verification failed')


def counts(raw):
    values = [int(n) for n in raw.splitlines()]
    require(len(values) == 5 and values[0] > 50 and values[1] and values[-1], 'empty schema')
    return values


def restore(image, data, expected):
    name = 'cloud-check-' + secrets.token_hex(6)
    cid = run([docker, 'create', '--pull=never', '--network=none', '--name', name,
               '--memory=768m', '--cpus=1', '--pids-limit=100', '--log-driver=none',
               '--tmpfs', '/var/lib/postgresql/data:rw,size=384m', '-e',
               'POSTGRES_HOST_AUTH_METHOD=trust', image, 'postgres',
               '-c', 'listen_addresses=', '-c', 'shared_buffers=32MB']).decode().strip()
    require(re.fullmatch('[0-9a-f]{64}', cid), 'invalid temporary container')
    try:
        run([docker, 'start', cid])
        for _ in range(60):
            try:
                # The entrypoint first starts a temporary server, wait for final PID 1.
                run([docker, 'exec', cid, 'sh', '-ec',
                     'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres'])
                break
            except RuntimeError:
                time.sleep(1)
        else:
            raise RuntimeError('isolated server did not start')
        run([docker, 'exec', '-i', cid, 'pg_restore', '--exit-on-error', '--no-owner',
             '--no-privileges', '-U', 'postgres', '-d', 'postgres'], data)
        actual = counts(run([docker, 'exec', cid, 'psql', '-XAtw', '-v', 'ON_ERROR_STOP=1',
                             '-U', 'postgres', '-d', 'postgres', '-c', sql]))
        print('Restored tables/users/storages/mounts/filecache', actual, flush=True)
        require(expected == actual, 'online counts changed; repeat in a quiet window')
    finally:
        run([docker, 'rm', '-fv', cid])


def main():
    require(os.geteuid() == 0 and os.uname().nodename == 'lab-control-01', 'wrong host or user')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    b['check_nas']()
    app, db = json.loads(run([docker, 'inspect', 'ra-app', 'ra-db']))
    require(db['Config']['Image'] == 'postgres:16-alpine' and db['State']['Running']
            and app['State']['Running'], 'unexpected cloud state')
    mounts = {m['Destination']: m for m in app['Mounts']}
    html = Path(mounts['/var/www/html']['Source'])
    require(mounts['/var/www/html']['Type'] == 'volume' and html.is_absolute()
            and html.name == '_data' and (html/'config/config.php').is_file(), 'app volume missing')
    nas = Path(mounts['/archive-store']['Source'])
    require(nas == Path('/mnt/nas/research-archive') and nas.resolve() == nas, 'NAS bind changed')
    print('Existing backup script static references', sorted(set(re.findall(
        r'pg_dumpall|pg_dump|nextcloud-data|/var/www/html|config.php|rsync|docker-compose|tar|archive-store',
        (archive/'scripts/backup.sh').read_text()))), flush=True)
    for kind, path in [('user data', nas/'nextcloud-data'), ('archive', nas/'archive')]:
        try:
            size = int(run(['/usr/bin/du', '-sx', '-B1', str(path)], timeout=45).split()[0])
            print(kind, 'allocated MiB', size//1048576, flush=True)
        except (RuntimeError, subprocess.TimeoutExpired):
            print(kind, 'size unavailable', flush=True)
    expected = counts(run(source+['exec psql -XAtw -v ON_ERROR_STOP=1 '+auth+' -c "$1"', 'check', sql]))
    stamp = datetime.datetime.now(b['TZ']).strftime(b['STAMP'])
    master = b['read'](b['ETCD_HOME']/'key', 32)
    require(len(master) == 32, 'recovery key unavailable')
    key = derive(master, stamp)
    dest = b['BASE']/'lab-cloud-rehearsal-v1'
    b['directory'](dest)
    folder = dest/stamp
    folder.mkdir(mode=0o700)
    print('Online rehearsal', stamp, flush=True)
    dump = run(source+['exec pg_dump -Fc -w --lock-wait-timeout=10s '+auth])
    require(dump.startswith(b'PGDMP') and len(dump) < 128*1024**2, 'unexpected dump')
    path = folder/'db.aes'
    b['atomic'](path, b['encrypt'](key, path.name, dump))
    restored = b['decrypt'](key, path)
    require(restored == dump, 'database readback mismatch')
    restore(db['Image'], restored, expected)
    print('PASS NAS database restored and isolated container removed', flush=True)
    # No Docker socket, PG data directory or archive-store inside the tar.
    includes = ['docker-compose.yml', 'scripts']
    includes += [x for x in ['.env', 'nginx'] if (archive/x).exists()]
    cmd = ['/usr/bin/tar', '--one-file-system', '--numeric-owner', '-czf', '-',
           '-C', str(archive), *includes, '-C', str(html.parent), html.name]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        with proc.stdout:
            info = save(folder, key, 'app', proc.stdout)
        require(proc.wait() == 0, 'application tar changed or unreadable')
    tar_check(folder, key, info)
    manifest = json.dumps(dict(app=info, db=hashlib.sha256(dump).hexdigest(),
                               counts=expected, images=[app['Image'],db['Image']])).encode()
    b['atomic'](folder/'manifest.aes', b['encrypt'](key, 'manifest.aes', manifest))
    require(b['decrypt'](key, folder/'manifest.aes') == manifest, 'manifest mismatch')
    print('PASS encrypted app tar readback', info[0], 'bytes. NAS data excluded. No cutover.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        import traceback
        line = [frame for frame in traceback.extract_tb(exc.__traceback__)
                if frame.filename == __file__][-1]
        detail = str(exc) if type(exc) == RuntimeError else type(exc).__name__
        raise SystemExit(f'Incomplete at {line.name} line {line.lineno}: {detail}') from None
