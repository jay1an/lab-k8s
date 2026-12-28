"""Check offline image IDs before any shared Buildah tags can change."""

import argparse
import fcntl
import json
import os
import subprocess
import tarfile
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent


def check_output(reference, existing):
    repository, _, tag = reference.rpartition(':')
    if (not repository or not re.fullmatch(r'[\w][\w.-]{0,127}', tag, re.ASCII)
            or tag == 'latest' or repository.startswith('-')):
        raise ValueError('choose an explicit version tag, e.g. lab.local/gpu-dev:local-01')
    # Buildah stores short local names under localhost.
    registry = repository.split('/')[0]
    if '/' not in repository or not (registry == 'localhost' or '.' in registry or ':' in registry):
        reference = 'localhost/' + reference
    if reference in existing:
        raise ValueError('output tag already exists, choose a new version')


def gpu_bases(series):
    """The static recipe and the pre-build inventory must use the same base pins."""
    recipe = series['pytorch-gpu']
    sources = [series[name]['image'] for name in recipe['bases']]
    text = (ROOT / recipe['dockerfile']).read_text()
    refs = re.findall(r'^\s*FROM\s+(\S+)', text, re.M | re.I)
    if not refs or refs != [image['reference'] for image in sources]:
        raise ValueError('Dockerfile and offline base list differ')
    for image in sources:
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', image['id']):
            raise ValueError('expected a complete local image ID')
        if not re.fullmatch(r'[0-9a-f]{64}', image['ociArchiveSha256']):
            raise ValueError('expected an offline archive checksum')
    return sources


def local_tags(images):
    names = {}
    for row in images:
        for name in row['names'] or []:
            if name in names:
                raise ValueError('duplicate image name in local store')
            names[name] = row['id']
    return names


def restore(bases, names):
    """Only fill missing local base tags, under the build script's exclusive lock."""
    sys.path.insert(0, str(ROOT.parents[1] / 'scripts/review'))
    from local import oci_input

    store = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'containers/storage'
    # build.sh passes its open store directory as fd 9. Direct invocation
    # must not infer an unlocked store or trust a piped inventory for writes.
    if not os.path.samestat(store.stat(), os.fstat(9)):
        raise ValueError('run through the GPU build script')
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
    builder = ['buildah', '--root', store, '--runroot', str(store) + '-runroot']

    def observed():
        data = subprocess.check_output([*builder, 'images', '--all', '--no-trunc', '--json'])
        return local_tags(json.loads(data))

    if observed() != names:
        raise ValueError('local tags changed before recovery')
    for base in bases:
        name = base['reference']
        if name in names:
            print(f'Already present {name}')
            continue
        identity = oci_input.load(
            builder, Path(base['ociArchive']), env=os.environ, config=base['id'],
            checksum=base['ociArchiveSha256'],
        )
        # The import carries no tag. Recheck the current store before naming it.
        if observed() != names:
            raise ValueError(f'local tags changed during import: {name}')
        subprocess.run([*builder, 'tag', identity, name], check=True)
        names[name] = base['id']
        if observed() != names:
            raise ValueError(f'check the restored local tag for {name}')
        print(f'Restored {name} {identity}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', nargs='?')
    parser.add_argument('--restore-bases', action='store_true')
    args = parser.parse_args()
    if bool(args.output) == args.restore_bases:
        parser.error('choose a new output tag or --restore-bases')
    names = local_tags(json.load(sys.stdin))
    if args.output:
        check_output(args.output, names)
    bases = gpu_bases(json.loads((ROOT / 'versions.json').read_text())['series'])
    for base in bases:
        name = base['reference']
        if name in names and names[name] != base['id']:
            raise ValueError(f'unexpected local base ID for {name}')
        if not args.restore_bases and name not in names:
            raise ValueError(f'missing {name}, restore with gpu-dev/build.sh --restore-bases')
    if args.restore_bases:
        restore(bases, names)


if __name__ == '__main__':
    try:
        main()
    except (KeyError, OSError, ValueError, TypeError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
