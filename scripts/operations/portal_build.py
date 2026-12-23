"""Build a pinned revision in its own Git worktree, independent of local edits.

Run from a clean or busy checkout with the portal's lockfile dependencies
already installed. This command does not connect to Kubernetes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/review'))
from local.scratch import temporary

APP = Path('web/lab-portal')
BUILD_ENV = {
    'VITE_PORTAL_ENV': 'production',
    'VITE_ALLOW_FIXTURE': 'false',
    'VITE_CODER_ACCESS_URL': 'https://coder.lab.apple1ab.site',
    'VITE_CODER_APP_HOSTNAME': '*.apps.lab.apple1ab.site',
    'VITE_IDP_RUNTIME_CONFIG': 'true',
    'VITE_IDP_TRUSTED_ISSUER': 'https://idp.lab.apple1ab.site/realms/lab-candidate',
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True, timeout=90).strip()


def signature(dist):
    manifest = json.loads((dist / 'build-metadata.json').read_bytes())
    if manifest['dirty'] is not False or not manifest['source_verified']:
        raise ValueError('expected clean tracked portal inputs')
    manifest['files'] = [f for f in manifest['files'] if not f['path'].endswith('.map')]
    return 'manifest:' + hashlib.sha256((json.dumps(manifest, indent=2) + '\n').encode()).hexdigest()


def build(revision, destination, expected=None):
    """Expose the build only after validation. Never replace a prior result."""
    if not re.fullmatch('[0-9a-f]{40}', revision) or git('rev-parse', '--verify', revision + '^{commit}') != revision:
        raise ValueError('expected a full Git commit')
    modules = ROOT / APP / 'node_modules'
    if not modules.is_dir():
        raise FileNotFoundError('install web/lab-portal lockfile dependencies first')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    clean_env = {k: v for k, v in os.environ.items() if not k.startswith(('VITE_', 'PORTAL_'))}
    clean_env.update(BUILD_ENV, PORTAL_SOURCE_REF=revision, SOURCE_DATE_EPOCH=git('show', '-s', '--format=%ct', revision))
    # Keep the large, disposable checkout and node_modules off the etcd disk
    # on control-01. Only the much smaller output needs an atomic local rename.
    with temporary('portal-build-') as tmp, tempfile.TemporaryDirectory(
            prefix='portal-output-', dir=destination.parent) as staging:
        checkout = Path(tmp) / 'src'
        git('worktree', 'add', '--quiet', '--detach', str(checkout), revision)
        try:
            app = checkout / APP
            if (app / 'package-lock.json').read_bytes() != (ROOT / APP / 'package-lock.json').read_bytes():
                raise ValueError('dependency lockfile differs from release')
            # Directory-only ignore patterns do not match a symlink itself.
            # Keep dependency caches, generated binaries and tests isolated.
            shutil.copytree(modules, app / 'node_modules', symlinks=True)
            subprocess.run(['npm', 'run', 'build'], cwd=app, env=clean_env, check=True, timeout=180)
            dist = app / 'dist'
            digest = signature(dist)
            print('Portal manifest', digest)
            if expected and digest != expected:
                raise ValueError('unexpected release manifest')
            shutil.copytree(dist, Path(staging) / 'output')
        finally:
            git('worktree', 'remove', str(checkout))
        (Path(staging) / 'output').rename(destination)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    args = parser.parse_args()
    build(args.revision, ROOT / 'target/portal-builds' / args.revision / 'dist')
