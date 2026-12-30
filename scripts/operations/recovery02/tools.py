"""Verify the separately provisioned Terraform/runtime tree, including the R50 helper."""
from hashlib import sha256
import subprocess

import archive_disk

from . import runtime
from .kube import require

SOURCE = runtime.STAGE_PACK
DEST = '/opt/lab/runtime'
SUMS = '152f61450ca2978fa4382126b64dfb6ab330cb0f50b4021318824913d62a5b48'
MANIFEST = 'e2ea707b71ba8e678181d11995b11be8aff944d5cb46e7d8d3694e5ede8cd463'
HELPER = 'lab-policy-helper-r50'
DIGEST = '118582555540368767cbdde724fb7a274e77179b8ea636aee693887a807dbaf7'


def check_pack():
    require(SOURCE.resolve(strict=True) == SOURCE, 'runtime location changed')
    for path in [SOURCE, *SOURCE.rglob('*')]:
        require(not path.is_symlink() and (path.is_file() or path.is_dir())
                and path.stat().st_uid == 0 and not path.stat().st_mode & 0o022,
                'unexpected local runtime file')
    require(sha256((SOURCE / 'SHA256SUMS').read_bytes()).hexdigest() == SUMS
            and sha256((SOURCE / 'manifest.json').read_bytes()).hexdigest() == MANIFEST,
            'runtime tree changed')
    expected = {row.split('  ', 1)[1] for row in (SOURCE / 'SHA256SUMS').read_text().splitlines()}
    files = {str(path.relative_to(SOURCE)) for path in SOURCE.rglob('*') if path.is_file()}
    require(files == expected | {'SHA256SUMS', 'manifest.json'}, 'runtime inventory changed')
    subprocess.run(['sha256sum', '--quiet', '-c', 'SHA256SUMS'], cwd=SOURCE, capture_output=True,
                   check=True, timeout=45)
    return runtime.pinned(archive_disk.ROOT / 'recovery-02', HELPER, DIGEST)


def install(ex):
    helper = check_pack()
    ex.transfer('coder', SOURCE, DEST, sorted(path.name for path in SOURCE.iterdir()))
    runtime.write(ex, 'coder', HELPER, helper, executable=True)
    ex.execute('coder', 'sh', '-ec', '''
        cd /opt/lab/runtime
        sha256sum -c SHA256SUMS >/dev/null
        cp /tmp/lab-policy-helper-r50 bin/
        chmod 0555 bin/lab-policy-helper-r50
        chmod -R a-w bin providers manifest.json SHA256SUMS terraformrc Dockerfile
        printf '%s  %s\\n' "$1" bin/lab-policy-helper-r50 "$2" manifest.json "$3" SHA256SUMS | sha256sum -c -
        HOME=/tmp CHECKPOINT_DISABLE=1 bin/terraform version -json >/dev/null
        HOME=/tmp bin/coder version >/dev/null
    ''', 'check', DIGEST, MANIFEST, SUMS, timeout=60)
    print('PASS restored Coder tools, Terraform, providers and both Policy helpers', flush=True)
