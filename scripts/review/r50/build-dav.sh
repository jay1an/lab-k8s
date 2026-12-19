#!/bin/bash
# Build a local OCI layout only. Never push or import the image into a node.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PATH="$PWD/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local
mkdir -p target
out=$(mktemp -d "$PWD/target/r50-dav.XXXXXXXX")
echo "Offline build directory $out"
src=deploy/coder-candidate/r50/cloud
mkdir -p "$out/context/bin"
cp "$src/Dockerfile" "$out/context/"
(cd "$src" && CGO_ENABLED=0 go build -trimpath -buildvcs=false -o "$out/context/bin/exchange-dav" ./cmd/exchange-dav)
cd "$out"
builder=(buildah --storage-driver vfs --root "$out/storage" --runroot "$out/run")
"${builder[@]}" bud --pull=never --network=none --timestamp 0 -t lab.local/lab-exchange-dav:r50 ./context
"${builder[@]}" push --digestfile "$out/digest" lab.local/lab-exchange-dav:r50 "oci:$out/oci:r50"
python3 -IB - <<'PY'
import hashlib,json,tarfile
from pathlib import Path
def blob(desc):
    alg,h=desc['digest'].split(':')
    p=Path('oci/blobs')/alg/h
    assert alg=='sha256' and p.stat().st_size==desc['size'] and hashlib.sha256(p.read_bytes()).hexdigest()==h
    return p
desc=json.loads(Path('oci/index.json').read_text())['manifests'][0]
assert desc['digest']==Path('digest').read_text().strip()
m=json.loads(blob(desc).read_text())
cfg=json.loads(blob(m['config']).read_text())
assert cfg['architecture']=='amd64' and cfg['os']=='linux'
assert cfg['config']['Entrypoint']==['/exchange-dav'] and cfg['config']['User']=='65532:65532'
assert len(m['layers'])==1
with tarfile.open(blob(m['layers'][0])) as tf:
    files=[a for a in tf if a.isfile()]
    assert len(files)==1 and files[0].name.removeprefix('./')=='exchange-dav'
    assert tf.extractfile(files[0]).read()==Path('context/bin/exchange-dav').read_bytes()
print('Verified OCI',desc['digest'])
PY
