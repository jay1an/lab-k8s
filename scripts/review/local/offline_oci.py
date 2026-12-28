"""Build local OCI releases without keeping an unpacked VFS store per release.

The three public shell entry points supply a fixed target. No registry, shared
container store or Kubernetes calls. All paths except the final export belong
to this invocation, even when compilation or image verification fails.
"""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'scripts/review'), str(ROOT / 'scripts/operations')]
import archive_disk
from local import scratch

TARGET = ROOT / 'target'
CLOUD = ROOT / 'deploy/coder-candidate/r50/cloud'
BASES = {
    'lab-runtime': ('prepare-r41-86bddf1.zWQWSb7z', 'e0452aad99c962df45414af2c821600190405eb0221d496ba15f61599222dde5'),
    'lab-policy': ('prepare-policy-r41r-1d854ca.dvGuoUVX', 'ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238'),
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def export_parent():
    TARGET.mkdir(exist_ok=True)
    if socket.gethostname() != 'lab-control-01':
        return TARGET
    # Do not stage large extracted layers on the etcd disk if /data is unavailable.
    archive_disk.check_volume()
    require(scratch.data_disk_available(scratch.DATA_DISK), '01 data disk unavailable or low on space')
    parent = archive_disk.ROOT / 'generated'
    parent.mkdir(mode=0o700, exist_ok=True)
    archive_disk.check_private(parent)
    return parent


@contextmanager
def workspace(parent):
    """Use Buildah's own rootless UID mapping to remove only this job's VFS tree."""
    require(os.geteuid() != 0, 'run the offline build as an ordinary user')
    work = Path(tempfile.mkdtemp(prefix='.lab-oci-', dir=parent))
    original = work.lstat()
    builder = ['buildah', '--storage-driver', 'vfs', '--root', work / 'store', '--runroot', work / 'run']
    try:
        yield work, builder
    finally:
        current = work.lstat()
        require(work.resolve() == work and os.path.samestat(original, current)
                and stat.S_ISDIR(current.st_mode) and current.st_uid == os.getuid()
                and stat.S_IMODE(current.st_mode) == 0o700, 'build scratch directory changed, refusing cleanup')
        if (work / 'store').exists() or (work / 'run').exists():
            subprocess.run([*builder, 'unshare', 'rm', '--one-file-system', '-rf', '--', work], check=True)
        else:
            shutil.rmtree(work)
        require(not os.path.lexists(work), 'private build store was not released')


def build_environment(work):
    env = dict(os.environ, PATH=f'{ROOT.parent}/tools/go/bin:{os.environ["PATH"]}',
               GOTOOLCHAIN='local', GOPROXY='off', CGO_ENABLED='0', TMPDIR=str(work), GOTMPDIR=str(work),
               LAB_EXCHANGE_SYNC_ENABLED='false')
    if work.parent != TARGET:
        env['GOCACHE'] = str(scratch.private_go_cache())
    return env


def verify_base(path, digest):
    with tarfile.open(path) as archive:
        manifest, = json.load(archive.extractfile('index.json'))['manifests']
        require(manifest['digest'] == 'sha256:' + digest
                and hashlib.file_digest(archive.extractfile('blobs/sha256/' + digest), 'sha256').hexdigest() == digest,
                'unexpected offline base manifest')


def verify_export(out, program, revision=None):
    """Check every blob and compare the new executable layer with the local build."""
    def blob(desc):
        alg, digest = desc['digest'].split(':')
        require(alg == 'sha256' and len(digest) == 64 and all(c in '0123456789abcdef' for c in digest),
                'invalid OCI digest')
        path = out / 'oci/blobs' / alg / digest
        with path.open('rb') as f:
            require(path.stat().st_size == desc['size'] and hashlib.file_digest(f, 'sha256').hexdigest() == digest,
                    'unexpected OCI blob')
        return path

    desc, = json.loads((out / 'oci/index.json').read_text())['manifests']
    require(desc['digest'] == (out / 'digest').read_text().strip(), 'export manifest drift')
    manifest = json.loads(blob(desc).read_text())
    cfg = json.loads(blob(manifest['config']).read_text())
    layers = [blob(desc) for desc in manifest['layers']]
    runtime = cfg['config']
    require((cfg['os'], cfg['architecture']) == ('linux', 'amd64') and layers, 'unexpected OCI runtime')
    if program == 'exchange-dav':
        require(len(layers) == 1 and runtime['Entrypoint'] == ['/exchange-dav']
                and runtime['User'] == '65532:65532', 'unexpected DAV runtime')
        files = {program: out / 'context/bin' / program}
    else:
        require(runtime['Entrypoint'] == ['/usr/local/bin/' + program]
                and runtime['Labels']['org.opencontainers.image.revision'] == revision, 'unexpected service runtime')
        files = {'usr/local/bin/' + entry.name: entry for entry in (out / 'bin').iterdir()}
    with tarfile.open(layers[-1]) as archive:
        for entry in archive:
            if entry.isdir():
                continue
            name = entry.name.removeprefix('./')
            require(entry.isfile() and name in files, 'unexpected file in executable layer')
            with files.pop(name).open('rb') as compiled:
                require(hashlib.file_digest(archive.extractfile(entry), 'sha256').digest()
                        == hashlib.file_digest(compiled, 'sha256').digest(), 'exported executable changed')
    require(not files, 'missing executable in export')
    print('Verified OCI', program, desc['digest'])


class Builder:
    def __init__(self, work, builder, release):
        self.env = build_environment(work)
        self.command = builder
        self.release = release

    def run(self, *cmd, cwd=ROOT, output=False):
        result = subprocess.run(cmd, cwd=cwd, env=self.env, check=True, text=True,
                                stdout=subprocess.PIPE if output else None)
        if output:
            return result.stdout.strip()

    def export(self, image, context, folder):
        self.run(*self.command, 'bud', '--network=none', '--pull=never', '--timestamp=0', '-t', image, context)
        self.run(*self.command, 'push', '--digestfile', folder / 'digest', image, f'oci:{folder}/oci:{self.release}')

    def compile_go(self, source, folder, program):
        self.run('go', 'build', '-trimpath', '-buildvcs=false', '-o', folder / 'bin' / program,
                 './cmd/' + program, cwd=source)

    def dav(self, out):
        context = out / 'context'
        (context / 'bin').mkdir(parents=True)
        shutil.copyfile(CLOUD / 'Dockerfile', context / 'Dockerfile')
        self.compile_go(CLOUD, context, 'exchange-dav')
        self.export('lab.local/lab-exchange-dav:r50', context, out)
        verify_export(out, 'exchange-dav')

    def control(self, out, runtime_only):
        apps = ['lab-policy'] if self.release == 'r55' else list(BASES)
        rev = self.run('git', 'rev-parse', 'HEAD', output=True)
        self.run('git', 'diff', '--quiet', 'HEAD', '--', *['services/' + app for app in apps])
        for app in (['lab-runtime'] if runtime_only else apps):
            base, digest = BASES[app]
            archive = TARGET / base / 'images' / (app + '.oci.tar')
            verify_base(archive, digest)
            image = f'localhost/{app}:{self.release}'
            local_id = self.run(*self.command, 'pull', '-q', f'oci-archive:{archive}', output=True)
            self.run(*self.command, 'tag', local_id, image + 'base')
            folder = out / app
            (folder / 'bin').mkdir(parents=True)
            source = ROOT / 'services' / app
            self.compile_go(source, folder, app)
            if app == 'lab-policy':
                self.compile_go(source, folder, 'lab-policy-exchange-sync')
                result = self.run(folder / 'bin/lab-policy-exchange-sync', output=True)
                require(json.loads(result)['sync_enabled'] is False, 'unexpected sync configuration')
            (folder / 'Containerfile').write_text(
                f'FROM {image}base\nCOPY bin/ /usr/local/bin/\nLABEL org.opencontainers.image.revision="{rev}"\n')
            self.export(image, folder, folder)
            verify_export(folder, app, rev)


def build(args):
    parent = export_parent()
    name = args.target + '.' + secrets.token_hex(8)
    destination = parent / name
    with workspace(parent) as (work, builder):
        build_job = Builder(work, builder, args.target.split('-')[0])
        out = work / 'output'
        out.mkdir(mode=0o700)
        if args.target == 'r50-dav':
            build_job.dav(out)
        else:
            build_job.control(out, args.runtime_only)

        # The export and private store share a filesystem. Publish only finished outputs.
        destination.mkdir(mode=0o700)
        out.replace(destination)
        if parent != TARGET:
            (TARGET / name).symlink_to(destination, target_is_directory=True)
    print('Offline build directory', TARGET / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=('r50-control', 'r55-control', 'r50-dav'))
    parser.add_argument('--runtime-only', action='store_true')
    args = parser.parse_args()
    if args.runtime_only and args.target != 'r50-control':
        parser.error('--runtime-only is only available for r50-control')
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    build(args)


if __name__ == '__main__':
    main()
