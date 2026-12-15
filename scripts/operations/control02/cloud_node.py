"""Run on 01 as jay1an. Check 02, transfer images and prepare host access only."""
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


def main():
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
            print('Transferring four images to private temporary storage on 02', flush=True)
            with tempfile.NamedTemporaryFile(dir=tmp) as bundle:
                subprocess.run(docker+['save', *expected], stdout=bundle, check=True)
                bundle.seek(0)
                digest = hashlib.file_digest(bundle, 'sha256').hexdigest()
                bundle.seek(0)
                token = secrets.token_hex(24)
                path = '/tmp/cloud02-'+token+'.tar'
                subprocess.run(remote+[host, 'umask 077; set -C; : > '+path], check=True)
                try:
                    subprocess.run(remote+[host, 'cat > '+path], stdin=bundle, check=True)
                    cmd = shlex.join(['sudo', '/usr/bin/python3', '-IB', '-c',
                                      (here/'cloud_target.py').read_text(), digest, json.dumps(expected), token])
                    subprocess.run(remote+['-tt', host, cmd], check=True)
                finally:
                    subprocess.run(remote+[host, 'unlink '+path], check=True)
        finally:
            subprocess.run(ssh+['-O', 'exit', host], check=False)


if __name__ == '__main__':
    main()
