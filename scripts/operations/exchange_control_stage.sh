#!/bin/bash
# Cache the two pinned control-plane images. No rollout, DB or RBAC changes.
set -euo pipefail
cd /home/jay1an/coder/development
case ${1:-} in
  --check-runtime|--stage-runtime) apps=(lab-runtime) ;;
  --check|--stage|'') apps=(lab-runtime lab-policy) ;;
  *) exit 2 ;;
esac
dir=$(mktemp -d)
host=jay1an@192.168.1.206
remote=(ssh -o StrictHostKeyChecking=yes -o ControlMaster=auto -o ControlPersist=60 -S "$dir/socket")
cleanup() {
  if [[ -S $dir/socket ]]; then "${remote[@]}" -O exit "$host" || true; fi
  rm -rf -- "$dir"
}
trap cleanup EXIT
python3 -IB - "$dir" "${apps[@]}" <<'PY'
from pathlib import Path
import hashlib,io,json,sys,tarfile
dest=Path(sys.argv[1])
for app,pin in [('lab-runtime','22cf937fa53924a4c04ade9dde1b9b3782a13a26ea0f00755e56ce306b913a7b'),
                ('lab-policy','ae4be608a64804246c62e3c87a231247cc7eba378ab6db7d5b3d38f712890886')]:
    if app not in sys.argv[2:]:
        continue
    base=Path('target/r50-control.l3yPd1h3')/app
    if app=='lab-runtime':
        base=Path('target/r50-control.WsGsk1IZ')/app
    root=base/'oci'
    ref=f'localhost/{app}@sha256:{pin}'
    desc,=json.loads((root/'index.json').read_text())['manifests']
    assert desc['digest']=='sha256:'+pin
    desc['annotations']={'io.containerd.image.name':ref}
    with tarfile.open(dest/(app+'.tar'),'w') as out:
        def write(name,data):
            item=tarfile.TarInfo(name)
            item.size=len(data)
            out.addfile(item,io.BytesIO(data))
        def blob(d):
            name='blobs/sha256/'+d['digest'].split(':')[1]
            data=(root/name).read_bytes()
            assert len(data)==d['size'] and 'sha256:'+hashlib.sha256(data).hexdigest()==d['digest']
            write(name,data)
            return data
        m=json.loads(blob(desc))
        cfg=json.loads(blob(m['config']))
        assert cfg['os']=='linux' and cfg['architecture']=='amd64'
        assert cfg['config']['Entrypoint']==['/usr/local/bin/'+app]
        for layer in m['layers']:
            data=blob(layer)
        with tarfile.open(fileobj=io.BytesIO(data)) as layer:
            files={f.name.removeprefix('./'):f for f in layer if f.isfile()}
            names=[app]+(['lab-policy-exchange-sync'] if app=='lab-policy' else [])
            assert set(files)=={'usr/local/bin/'+n for n in names}
            for n in names:
                f=files['usr/local/bin/'+n]
                assert f.mode & 1 and layer.extractfile(f).read()==(base/'bin'/n).read_bytes()
        write('oci-layout',b'{"imageLayoutVersion":"1.0.0"}')
        write('index.json',json.dumps(dict(schemaVersion=2,manifests=[desc])).encode())
    (dest/(app+'.ref')).write_text(ref)
    print('Verified',ref)
PY
[[ ${1:-} == --stage* ]] || exit 0
[[ $(hostname -s) == lab-control-01 ]]
if [[ $1 == --stage ]]; then
  [[ $("${remote[@]}" "$host" hostname -s) == lab-control-02 ]]
fi
importer=$(cat <<'REMOTE'
set -euo pipefail
[[ $(hostname -s) == "$1" ]]
ref=$2
file=$3
[[ "$file" =~ ^/var/tmp/r50-control[.][A-Za-z0-9]{10}$ ]]
trap 'rm -f -- "$file"' EXIT
echo "$4  $file" | sha256sum -c -
sudo -v
images() { sudo -n /usr/bin/ctr -n k8s.io images "$@"; }
digest() { images list | awk -v ref="$ref" '$1==ref {print $3}'; }
if [[ -z $(digest) ]]; then
  images import --local --platform linux/amd64 --digests --skip-digest-for-named "$file"
fi
[[ $(digest) == "${ref##*@}" ]]
echo "PASS $1 $ref"
REMOTE
)
for app in "${apps[@]}"; do
  ref=$(cat "$dir/$app.ref")
  archive=$dir/$app.tar
  hash=$(sha256sum "$archive"|cut -d' ' -f1)
  if [[ $app == lab-runtime ]]; then
    file=$(mktemp /var/tmp/r50-control.XXXXXXXXXX)
    mv "$archive" "$file"
    bash -c "$importer" stage lab-control-01 "$ref" "$file" "$hash"
  else
    file=$("${remote[@]}" "$host" 'mktemp /var/tmp/r50-control.XXXXXXXXXX')
    [[ $file =~ ^/var/tmp/r50-control[.][A-Za-z0-9]{10}$ ]]
    "${remote[@]}" "$host" "cat > $file || { rm -f -- $file; exit 1; }" < "$archive"
    printf -v quoted '%q' "$importer"
    "${remote[@]}" -tt "$host" "bash -c $quoted stage lab-control-02 $ref $file $hash"
  fi
done
echo 'PASS cached only. No deployment changes.'
