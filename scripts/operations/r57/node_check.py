"""Generate an inert OCI sample locally. Check containerd/CRI only, never run it."""
import argparse
import base64
import json
from pathlib import Path
import secrets
import shlex
import subprocess
import sys
import tempfile
import zlib

root = Path(__file__).resolve().parents[3]
images = root / 'deploy/workspace-images'
sys.path[:0] = [str(images / p) for p in ('personal-ingest', 'personal-runtime')]
import sample_image
import oci

REMOTE = r'''
import base64,hashlib,json,pathlib,socket,subprocess,sys,tempfile,time,zlib
node,digest,config,media,checksum,encoded=sys.argv[1:]
if socket.gethostname().split('.')[0]!=node: sys.exit('wrong node')
data=zlib.decompress(base64.b64decode(encoded))
if hashlib.sha256(data).hexdigest()!=checksum: sys.exit('transfer mismatch')
ref='lab.local/personal@'+digest
ctr=['sudo','-n','/usr/bin/ctr','--namespace','k8s.io']
def rows():
    raw=subprocess.check_output(ctr+['images','list'],text=True,timeout=45)
    lines=raw.splitlines()
    if not lines or lines[0].split()[:3]!=['REF','TYPE','DIGEST']: sys.exit('unexpected ctr header')
    return [line.split()[:3] for line in lines[1:] if line.strip() and line.split()[0]==ref]
if rows(): sys.exit('sample already present, refusing to modify')
with tempfile.TemporaryDirectory() as folder:
    p=pathlib.Path(folder)/'sample.oci'
    p.write_bytes(data)
    try:
        print(node,'checking cold import',ref,flush=True)
        subprocess.run(ctr+['images','import','--base-name','lab.local/personal','--digests',
                            '--platform','linux/amd64',str(p)],check=True,timeout=90)
        if rows()!=[[ref,media,digest]]: sys.exit('exact target missing after import')
        for _ in range(15):
            result=subprocess.run(['sudo','-n','/usr/bin/crictl','--runtime-endpoint',
                'unix:///run/containerd/containerd.sock','inspecti','--output','json',ref],
                text=True,capture_output=True,timeout=10)
            if result.returncode==0:
                status=json.loads(result.stdout)['status']
                if status.get('id')==config and ref in status.get('repoDigests',[]): break
            time.sleep(1)
        else: sys.exit('CRI reference/config mismatch or unavailable')
        print('PASS',node,'manifest, CRI repoDigests and config ID')
    finally:
        if rows()==[[ref,media,digest]]:
            subprocess.run(ctr+['images','rm',ref],check=True,timeout=30)
            if rows(): sys.exit('sample cleanup failed')
            print('PASS',node,'sample reference removed')
'''

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-nodes', action='store_true')
    args = parser.parse_args()
    compile(REMOTE, 'remote-check', 'exec')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'sample.oci'
        digest = sample_image.write_oci(path, env=['LAB_CHECK='+secrets.token_hex(16)])
        info = oci.verify_archive(path, digest)
        data = path.read_bytes()
        import hashlib
        payload = [digest, info['config_digest'], info['media_type'],
                   hashlib.sha256(data).hexdigest(), base64.b64encode(zlib.compress(data)).decode()]
    print('PASS local anonymous OCI and config verified',flush=True)
    if not args.check_nodes:
        return
    for node, ip in [('lab-t4-01','210'), ('lab-t4-02','211')]:
        command = shlex.join(['/usr/bin/python3','-IB','-c',REMOTE,node,*payload])
        proc = subprocess.run(['ssh','-tt','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
                               'jay1an@192.168.1.'+ip, 'sudo -v && exec '+command])
        if proc.returncode:
            sys.exit('Stopped at '+node)
    print('PASS both nodes. No workload started or feature enabled.')

if __name__ == '__main__':
    main()
