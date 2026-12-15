"""Run on 01 as jay1an. Check 02, transfer images and prepare host access only."""
import argparse
import tarfile
import hashlib
import json
from pathlib import Path
import runpy
import shlex
import secrets
import subprocess
import tempfile

here = Path(__file__).resolve().parent
stage = runpy.run_path(str(here/'stage.py'))
require = stage['require']
names = {'ra-app': ('nextcloud:stable-apache-nas99', '401a8e736e0d'),
         'ra-web': ('nginx:1.27-alpine', '65645c7bb6a0'),
         'ra-db': ('postgres:16-alpine', 'f2f98726820d'),
         'ra-redis': ('redis:7-alpine', '7f7d30b7fdd0')}


def configs(bundle, expected):
    # Docker's compatibility manifest ties each exported tag to its actual
    # platform config, even when Docker reports an image index as .Id.
    bundle.seek(0)
    with tarfile.open(fileobj=bundle, mode='r:') as archive:
        def read(name):
            entry = archive.getmember(name)
            require(entry.isfile() and 0 < entry.size <= 16*1024**2, 'invalid metadata')
            return archive.extractfile(entry).read()
        rows = json.loads(read('manifest.json'))
        result = {}
        for tag, image_id in expected.items():
            aliases = {tag, 'docker.io/library/'+tag, 'library/'+tag}
            matches = set()
            for row in rows:
                if not aliases.intersection(row.get('RepoTags') or []):
                    continue
                raw = read(row['Config'])
                obj = json.loads(raw)
                if (obj.get('os'), obj.get('architecture')) == ('linux', 'amd64'):
                    matches.add('sha256:'+hashlib.sha256(raw).hexdigest())
            require(len(matches) == 1, 'missing or ambiguous exported linux/amd64 config for '+tag)
            result[tag] = {'id': image_id, 'config': matches.pop()}
        return result


def main(reuse):
    stage['preflight']()
    subprocess.run(['sudo', '-v'], check=True)
    docker = ['sudo', '-n', '/usr/bin/docker']
    expected = {}
    for name, (tag, prefix) in names.items():
        cid = subprocess.check_output(docker+['inspect', '-f', '{{.Image}}', name], text=True).strip()
        image = subprocess.check_output(docker+['image', 'inspect', '-f', '{{.Id}}', tag], text=True).strip()
        require(cid == image and cid.startswith('sha256:'+prefix), 'image changed: '+name)
        expected[tag] = image
    with tempfile.TemporaryDirectory(prefix='cloud02-') as tmp:
        ssh = ['ssh', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10',
               '-S', tmp+'/master']
        host = 'jay1an@192.168.1.206'
        subprocess.run(ssh+['-MNf', host], check=True)
        try:
            remote = ssh+['-o', 'BatchMode=yes']
            subprocess.run(remote+[host, 'test "$(hostname -s)" = lab-control-02 && '
                            'test "$(cat /etc/machine-id)" = 06ad7c7d67d14b999bf0a196f0142435'], check=True)
            print('Reading linux/amd64 config digests from 01 Docker export', flush=True)
            with tempfile.NamedTemporaryFile(dir=tmp) as bundle:
                subprocess.run(docker+['save', *expected], stdout=bundle, check=True)
                metadata = configs(bundle, expected)
                for name, (tag, _) in names.items():
                    for args, field in [(['inspect'], 'Image'), (['image','inspect'], 'Id')]:
                        ref = name if field == 'Image' else tag
                        actual = subprocess.check_output(docker+args+['-f', '{{.'+field+'}}', ref],
                                                         text=True).strip()
                        require(actual == expected[tag], 'image changed during export: '+tag)
                def verify(digest, token):
                    cmd = shlex.join(['sudo', '/usr/bin/python3', '-IB', '-c',
                                      (here/'cloud_target.py').read_text(), digest,
                                      json.dumps(metadata), token])
                    status = subprocess.run(remote+['-tt', host, cmd]).returncode
                    if status:
                        raise SystemExit('02 check stopped (exit '+str(status)+'). See diagnostic above.')
                if reuse:
                    print('Checking existing 02 staging cache, no transfer', flush=True)
                    verify('cached', '-')
                    return
                bundle.seek(0)
                digest = hashlib.file_digest(bundle, 'sha256').hexdigest()
                bundle.seek(0)
                token = secrets.token_hex(24)
                path = '/tmp/cloud02-'+token+'.tar'
                subprocess.run(remote+[host, 'umask 077; set -C; : > '+path], check=True)
                try:
                    subprocess.run(remote+[host, 'cat > '+path], stdin=bundle, check=True)
                    verify(digest, token)
                finally:
                    subprocess.run(remote+[host, 'unlink '+path], check=True)
        finally:
            subprocess.run(ssh+['-O', 'exit', host], check=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reuse', action='store_true', help='verify previously imported images on 02')
    main(parser.parse_args().reuse)
