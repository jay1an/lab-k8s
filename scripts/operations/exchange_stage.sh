#!/bin/bash
set -euo pipefail
cd /home/jay1an/coder/development
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
refs=()
names=(bootstrap dav)
case ${1:-} in
  --stage-dav|--check-r73-dav|--stage-r73-dav) names=(dav) ;;
esac
if [[ ${1:-} == --stage-r73-dav ]]; then
  [[ $(kubectl config current-context) == kubernetes-admin@lab-gpu-cloud ]]
fi
for name in "${names[@]}"; do
  if [[ $name = bootstrap ]]; then
    layout=target/r50-review-aa6/live09/boot-oci
    pin=71f4eeb52f9aaeb7e7d223cc4a91df000aeb2089c2aed56d266eb06e2859ee0d
  elif [[ ${1:-} == --check-r73-dav || ${1:-} == --stage-r73-dav ]]; then
    candidate=$(python3 -IB scripts/operations/r73/dav_image.py)
    read -r pin layout <<<"$candidate"
    [[ $pin =~ ^[a-f0-9]{64}$ && $layout =~ ^target/r50-dav\.[a-zA-Z0-9]+/oci$ ]]
  else
    layout=target/r50-dav.rhq9XCFC/oci
    pin=5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed
    # Only the original December 19 import created these dated aliases.
    if [[ ${1:-} == --repair ]]; then pin=041b5ec5e5b01a5aab0e0828541930a0f830d1896c3deb6e9bf855cd0b7149a3; fi
  fi
  ref=lab.local/lab-exchange-$name@sha256:$pin
  refs+=("$ref")
  if [[ ${1:-} == --repair ]]; then continue; fi
  python3 -IB - "$dir" "$layout" "$ref" <<'PY'
from pathlib import Path
import hashlib,json,sys
dest,src=map(Path,sys.argv[1:3])
ref=sys.argv[3]
def blob(d):
    key='blobs/sha256/'+d['digest'].split(':')[1]
    raw=(src/key).read_bytes()
    assert 'sha256:'+hashlib.sha256(raw).hexdigest()==d['digest'] and len(raw)==d['size']
    (dest/key).parent.mkdir(parents=True,exist_ok=True)
    (dest/key).write_bytes(raw)
    return raw
d=json.loads((src/'index.json').read_text())['manifests'][0]
assert ref.split('@')[1]==d['digest']
m=json.loads(blob(d))
blob(m['config'])
for entry in m['layers']: blob(entry)
d['annotations']={'io.containerd.image.name':ref}
p=dest/'index.json'
index=json.loads(p.read_text()) if p.exists() else dict(schemaVersion=2,manifests=[])
index['manifests'].append(d)
p.write_text(json.dumps(index))
(dest/'oci-layout').write_text('{"imageLayoutVersion":"1.0.0"}')
print('Verified',ref)
PY
done
case ${1:-} in
  --stage|--stage-dav|--stage-r73-dav) tar -C "$dir" -cf "$dir/images.tar" index.json oci-layout blobs ;;
  --check-r73-dav) echo 'PASS checked offline image only. No transfer.'; exit 0 ;;
  --repair) ;;
  *) exit 0 ;;
esac
for i in 1 2; do
  host=jay1an@192.168.1.$((209+i))
  sshcmd=(ssh -o StrictHostKeyChecking=yes -o ControlMaster=auto -o ControlPersist=45s -S "$dir/control$i")
  [[ $("${sshcmd[@]}" "$host" hostname -s) = "lab-t4-0$i" ]]
  if [[ $1 == --repair ]]; then
    remote=$(cat <<'REMOTE'
set -euo pipefail
sudo -v
images() { sudo -n /usr/bin/ctr -n k8s.io images "$@"; }
digest() { images list | awk -v ref="$1" '$1==ref {print $3}'; }
for ref in "$@"; do
  pin=${ref##*@}
  short=import-2026-12-19@$pin
  full=docker.io/library/$short
  [[ $(digest "$ref") == "$pin" && $(digest "$short") == "$pin" ]]
  existing=$(digest "$full")
  if [[ -z $existing ]]; then
    images tag --local "$ref" "$full"
  fi
  [[ $(digest "$full") == "$pin" ]]
  echo "Verified $full"
done
REMOTE
)
    printf -v quoted '%q' "$remote"
    "${sshcmd[@]}" -tt "$host" "bash -c $quoted repair ${refs[*]}"
    "${sshcmd[@]}" -O exit "$host"
    echo "PASS aliases lab-t4-0$i"
    continue
  fi
  file=$("${sshcmd[@]}" "$host" 'mktemp /var/tmp/lab-r50.XXXXXXXXXX')
  [[ $file =~ ^/var/tmp/lab-r50[.][a-zA-Z0-9]{10}$ ]]
  "${sshcmd[@]}" "$host" "cat > $file" < "$dir/images.tar"
  hash=$(sha256sum "$dir/images.tar" | cut -d' ' -f1)
  "${sshcmd[@]}" -tt "$host" "set -e; trap 'rm -f -- $file' EXIT; echo '$hash  $file' | sha256sum -c -; sudo -v; sudo -n /usr/bin/ctr -n k8s.io images import --local --platform linux/amd64 --digests --skip-digest-for-named $file; for ref in ${refs[*]}; do sudo -n /usr/bin/ctr -n k8s.io images list -q | grep -Fx \"\$ref\"; done"
  "${sshcmd[@]}" -O exit "$host"
  echo "PASS lab-t4-0$i"
done
if [[ $1 == --stage-r73-dav ]]; then
  python3 -IBu scripts/operations/exchange_cache.py --r73
  echo 'PASS cached candidate only. No production switch.'
fi
