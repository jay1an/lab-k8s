#!/usr/bin/env bash
# Stage only a separate, digest-pinned executable on the provisioner host.
set -euo pipefail
cd /home/jay1an/coder/development
[[ $(hostname -s) == lab-control-01 && $(id -u) != 0 ]]
[[ ${1:-} == --check || ${1:-} == --trial ]]
sha=118582555540368767cbdde724fb7a274e77179b8ea636aee693887a807dbaf7
file=target/r50-acceptance/lab-policy-helper-r50
echo "$sha  $file" | sha256sum -c -
[[ $(kubectl get pv lab-platform-runtime-02 -o jsonpath='{.spec.local.path}') == /var/lib/lab-platform-02/runtime-pack ]]
install_remote=$(cat <<'REMOTE'
set -euo pipefail
cd /var/lib/lab-platform-02/runtime-pack/bin
[[ $(pwd -P) == /var/lib/lab-platform-02/runtime-pack/bin && $(stat -c %u .) == 0 ]]
[[ $(hostname -s) == lab-control-02 && $(cat /etc/machine-id) == 06ad7c7d67d14b999bf0a196f0142435 ]]
echo "6bf27171ed966061791f2758561181eebde85c8a6b08ef403c4960ff4a757a3e  lab-policy-helper" | sha256sum -c -
dst=lab-policy-helper-r50
[[ ! -L $dst ]]
if [[ ! -e $dst ]]; then
    tmp=$(mktemp .r50.XXXXXXXX)
    trap 'rm -f -- "$tmp"' EXIT
    cat "$1" > "$tmp"
    echo "$2  $tmp" | sha256sum -c -
    chmod 0555 "$tmp"
    ln "$tmp" "$dst"
fi
echo "$2  $dst" | sha256sum -c -
[[ $(stat -c %u:%a "$dst") == 0:555 ]]
REMOTE
)
bash -n <<<"$install_remote"
python3 -IBu scripts/operations/exchange_workspace.py --check
[[ $1 == --trial ]] || exit 0
socketdir=$(mktemp -d)
host=jay1an@192.168.1.206
client=(ssh -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -S "$socketdir/ssh")
remote=
cleanup() {
    if [[ $remote =~ ^/tmp/lab-r50-[a-zA-Z0-9]{10}$ ]]; then
        "${client[@]}" -o BatchMode=yes "$host" "rm -f -- $remote" || true
    fi
    "${client[@]}" -O exit "$host" || true
    rmdir "$socketdir" || true
}
trap cleanup EXIT
"${client[@]}" -MNf "$host"
[[ $("${client[@]}" "$host" 'cat /etc/machine-id') == 06ad7c7d67d14b999bf0a196f0142435 ]]
remote=$("${client[@]}" "$host" 'mktemp /tmp/lab-r50-XXXXXXXXXX')
[[ $remote =~ ^/tmp/lab-r50-[a-zA-Z0-9]{10}$ ]]
"${client[@]}" "$host" "cat > $remote" < "$file"
remote_cmd=$(python3 -IB -c 'import shlex,sys; print(shlex.join(["sudo","/bin/bash","-ec",sys.argv[1],"r50",*sys.argv[2:]]))' "$install_remote" "$remote" "$sha")
"${client[@]}" -tt "$host" "$remote_cmd"
cleanup
trap - EXIT
python3 -IBu scripts/operations/exchange_workspace.py --trial
