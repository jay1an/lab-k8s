#!/bin/bash
# Offline: reuse both deployed base manifests, replace only the binaries.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PATH="$PWD/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local CGO_ENABLED=0
out=$(mktemp -d "$PWD/target/r50-control.XXXXXXXX")
echo "$out"
rev=$(git rev-parse HEAD)
git diff --quiet HEAD -- services/lab-policy services/lab-runtime
b=(buildah --storage-driver vfs --root "$out/store" --runroot "$out/run")
apps=(lab-runtime lab-policy)
case ${1:-} in
  --runtime-only) apps=(lab-runtime) ;;
  '') ;;
  *) exit 2 ;;
esac
for app in "${apps[@]}"; do
  if [[ $app == lab-runtime ]]; then
    src=target/prepare-r41-86bddf1.zWQWSb7z/images/lab-runtime.oci.tar
    old=e0452aad99c962df45414af2c821600190405eb0221d496ba15f61599222dde5
  else
    src=target/prepare-policy-r41r-1d854ca.dvGuoUVX/images/lab-policy.oci.tar
    old=ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238
  fi
  python3 -IB - "$src" "$old" <<'PY'
import tarfile,sys,json,hashlib
with tarfile.open(sys.argv[1]) as t:
    m,=json.load(t.extractfile('index.json'))['manifests']
    assert m['digest']=='sha256:'+sys.argv[2]
    assert hashlib.sha256(t.extractfile('blobs/sha256/'+sys.argv[2]).read()).hexdigest()==sys.argv[2]
PY
  id=$("${b[@]}" pull -q "oci-archive:$PWD/$src")
  "${b[@]}" tag "$id" "localhost/$app:r50base"
  d=$out/$app
  mkdir -p "$d/bin"
  (cd services/"$app"; go build -trimpath -buildvcs=false -o "$d/bin/$app" "./cmd/$app")
  if [[ $app == lab-policy ]]; then
    (cd services/lab-policy; go build -trimpath -buildvcs=false -o "$d/bin/lab-policy-exchange-sync" ./cmd/lab-policy-exchange-sync)
    "$d/bin/lab-policy-exchange-sync" | grep '"sync_enabled":false'
  fi
  printf 'FROM localhost/%s:r50base\nCOPY bin/ /usr/local/bin/\nLABEL org.opencontainers.image.revision="%s"\n' "$app" "$rev" >"$d/Containerfile"
  "${b[@]}" bud --network=none --pull=never --timestamp=0 -t "localhost/$app:r50" "$d"
  "${b[@]}" push --digestfile "$d/digest" "localhost/$app:r50" "oci:$d/oci:r50"
  echo "$app $(cat "$d/digest")"
done
