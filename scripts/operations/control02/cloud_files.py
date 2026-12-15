"""Online file rehearsal. No writes to production volumes. Not a cutover snapshot."""
import hashlib
import json
import os
from pathlib import Path
import resource
import runpy
import shutil
import subprocess
import tarfile
import tempfile
from datetime import datetime

cloud = runpy.run_path(str(Path(__file__).with_name('cloud_rehearsal.py')))
b, require = cloud['b'], cloud['require']
roots = ('nextcloud-data', 'archive', 'inbox', 'review', 'manifests')
limit = 1536 * 1024**2


def extract(stream, target):
    """Rebuild regular files under a private empty tmpfs directory, never follow links."""
    files = size = 0
    with tarfile.open(fileobj=stream, mode='r|') as archive:
        for member in archive:
            path = Path(member.name)
            require(path.parts and path.parts[0] in roots and '..' not in path.parts,
                    'unexpected path')
            dest = target/path
            if member.isdir():
                dest.mkdir(mode=0o700, parents=True, exist_ok=True)
                continue
            require(member.isreg() and 0 <= member.size <= limit-size, 'unexpected entry')
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with archive.extractfile(member) as src, dest.open('xb') as out:
                while block := src.read(1024**2):
                    digest.update(block)
                    out.write(block)
            with dest.open('rb') as restored:
                require(dest.stat().st_size == member.size and
                        hashlib.file_digest(restored, 'sha256').digest() == digest.digest(),
                        'file readback mismatch')
            files += 1
            size += member.size
    require(files and all((target/r).is_dir() for r in roots), 'missing data directories')
    return files, size


def main():
    require(os.geteuid() == 0 and os.uname().nodename == 'lab-control-01', 'wrong host or user')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    b['check_nas']()
    source = Path('/mnt/nas/research-archive')
    require(source.resolve() == source and all((source/r).is_dir() and
            (source/r).resolve() == source/r and (source/r).stat().st_dev == b['BASE'].stat().st_dev
            for r in roots), 'source mismatch')
    require(b['run'](['findmnt', '-n', '-T', '/dev/shm', '-o', 'FSTYPE']).strip() == b'tmpfs'
            and shutil.disk_usage('/dev/shm').free > 2*limit + 256*1024**2, 'tmpfs unavailable')
    stage = Path('/mnt/nas/.lab-library-stage-r45')
    print('Library staging empty', stage.is_dir() and not any(stage.iterdir()), flush=True)
    print('Publisher state directory', Path('/var/lib/lab-library-auto-r45/publisher-r45').is_dir())
    live = json.loads(b['run'](['/usr/bin/docker', 'inspect', 'ra-app', 'ra-web', 'ra-db', 'ra-redis']))
    for item in live:
        print(item['Name'], 'image', item['Image'][:19], 'ports',
              sorted(item['NetworkSettings']['Ports'] or {}), 'restart', item['HostConfig']['RestartPolicy']['Name'])
    stamp = datetime.now(b['TZ']).strftime(b['STAMP'])
    master = b['read'](b['ETCD_HOME']/'key', 32)
    require(len(master) == 32, 'missing recovery key')
    key = cloud['derive'](master, 'files-'+stamp)
    base = b['BASE']/'lab-cloud-files-v1'
    b['directory'](base)
    folder = base/stamp
    folder.mkdir(mode=0o700)
    print('File rehearsal', stamp, flush=True)
    cmd = ['/usr/bin/tar', '--one-file-system', '--numeric-owner', '--acls', '--xattrs',
           '-cf', '-', '-C', str(source), *roots]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as tar:
        with tar.stdout:
            info = cloud['save'](folder, key, 'files', tar.stdout, limit=limit)
        require(tar.wait() == 0, 'source changed or unreadable')
    with tempfile.TemporaryFile(dir='/dev/shm') as buf:
        cloud['recover'](folder, key, 'files', info, buf)
        buf.seek(0)
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            files, size = extract(buf, Path(tmp))
        buf.seek(0)
        check = subprocess.run(['/usr/bin/tar', '--compare', '--numeric-owner', '-f', '-',
                                '-C', str(source)], stdin=buf,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        require(check.returncode == 0, 'live files changed or differ from backup')
    manifest = json.dumps(dict(files=info, count=files, bytes=size, roots=roots)).encode()
    b['atomic'](folder/'manifest.aes', b['encrypt'](key, 'manifest.aes', manifest))
    require(b['decrypt'](key, folder/'manifest.aes') == manifest, 'manifest mismatch')
    print('PASS encrypted NAS file restore and comparison', files, 'files', size, 'bytes')
    print('Temporary files removed. Separate online rehearsal only. No cutover.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        detail = str(exc) if type(exc) == RuntimeError else type(exc).__name__
        raise SystemExit('File rehearsal incomplete: '+detail) from None
