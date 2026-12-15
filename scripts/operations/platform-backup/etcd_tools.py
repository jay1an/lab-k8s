"""Extract only pinned static binaries from the lab's verified Kubernetes OCI cache."""
import hashlib
import io
import json
from pathlib import Path
import tarfile

IMAGE=Path('/home/jay1an/lab-k8s-rebuild-20261110/offline/05-Images-linux-amd64/01-kubernetes.tar')
DIGEST='db36129718a8b301a17b50bd021d17e37be0d59a6f88fba5a5d4da945284d294'
CONFIG='sha256:ee85eb1f0edd27fd11e3bed20f21a4001ad63107eb2f8d489429648a799c0e86'


def binaries():
    with IMAGE.open('rb') as stream:
        raw=stream.read(150_000_000)
    if hashlib.sha256(raw).hexdigest()!=DIGEST:
        raise RuntimeError('offline cache mismatch')
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        def blob(desc):
            b=archive.extractfile('blobs/'+desc['digest'].replace(':','/')).read()
            if 'sha256:'+hashlib.sha256(b).hexdigest()!=desc['digest']:
                raise RuntimeError('invalid layer')
            return b
        images=json.load(archive.extractfile('index.json'))['manifests']
        info=json.loads(blob(next(i for i in images if i['annotations'].get('io.containerd.image.name')=='registry.k8s.io/etcd:3.6.8-0')))
        if info['config']['digest']!=CONFIG:
            raise RuntimeError('etcd image changed')
        tools={}
        for layer in info['layers']:
            with tarfile.open(fileobj=io.BytesIO(blob(layer))) as t:
                for member in t:
                    if member.isfile() and member.name in ('usr/local/bin/etcd','usr/local/bin/etcdctl','usr/local/bin/etcdutl'):
                        tools[Path(member.name).name]=t.extractfile(member).read()
        if len(tools)!=3:
            raise RuntimeError('missing binary')
        return tools
