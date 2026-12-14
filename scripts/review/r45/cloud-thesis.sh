#!/usr/bin/env bash
# Run from W2 checkout. Reuse its disposable instance, never live accounts.
set -euo pipefail
src=deploy/coder-candidate/r45/thesis
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
cp "$src"/{nextcloud_thesis.py,run-nextcloud-integration.sh} "$scratch/"
cat >> "$scratch/run-nextcloud-integration.sh" <<'CHECK'

curl -fsS -u "s2:$p" -X PUT --data-binary student -o /dev/null "$base/s2/thesis-s2/MANIFEST.json"
python3 "$HERE/nextcloud_thesis.py" --base "http://127.0.0.1:$port" --teacher teacher --password-file <(printf %s "$p") --owner s2 --receive-root "$receive" | grep -q reserved
test ! -e "$receive/s2"
if (python3 "$HERE/nextcloud_thesis.py" --base "http://127.0.0.1:$port" --teacher s1 --password-file <(printf %s "$p") --owner s1 --receive-root "$receive" || true) | grep -q permission; then :; else echo "student archive not denied" >&2; exit 1; fi
$php occ group:adduser admin admin2 >/dev/null
confirm() {
 python3 "$HERE/nextcloud_thesis.py" --base "http://127.0.0.1:$port" --teacher "$1" --password-file <(printf %s "$p") --owner s1 --receive-root "$d/$2"
}
confirm admin2 adminbatch | grep -q queued_for_watcher
if confirm platform plainbatch >"$d/denial"; then exit 1; fi
grep -q permission "$d/denial"
test ! -e "$d/plainbatch/s1"
failed=0
gid=$(printf '1_0_/lab-teachers' | sha256sum |cut -d' ' -f1)
$php occ group:add "$gid" >/dev/null
$php occ group:adduser "$gid" teacher >/dev/null
$php occ groupfolders:group 1 "$gid"
$php occ group:removeuser lab-teachers teacher >/dev/null
test "$(curl -sS -u "teacher:$p" -o /dev/null -w '%{http_code}' "$base/teacher/thesis-s1/a.pdf")" = 200
if ! confirm teacher mapped || ! test -f "$d/mapped/s1/a.pdf"; then
 echo "FAIL: teacher with mapped provider 1 group can read but cannot archive"
 failed=1
fi
curl -fsS -u "s1:$p" -X PUT --data-binary final -o /dev/null "$base/s1/thesis-s1/%E8%AE%BA%E6%96%87%20%231.pdf"
if ! confirm admin2 unicode || ! printf final | cmp - "$d/unicode/s1/论文 #1.pdf"; then
 echo "FAIL: submitted filename or content not preserved"
 failed=1
fi
exit "$failed"
CHECK
NO_PROXY=127.0.0.1 bash "$scratch/run-nextcloud-integration.sh"
