#!/usr/bin/env bash
set -euo pipefail
QA=${QA:-/home/jay1an/coder/development/target/review-r45.Q8MXYK2w}
GF_ZIP=${GF_ZIP:-/home/jay1an/coder/development/target/r45-cloud-03-qa/groupfolders-22.0.7.zip}
HERE=$(cd "$(dirname "$0")" && pwd)
export LAB_THESIS_ISOLATED=1
export LAB_THESIS_OIDC_PROVIDER_ID=${LAB_THESIS_OIDC_PROVIDER_ID:-1}
test -f "$GF_ZIP" || { echo "GF_ZIP missing: $GF_ZIP" >&2; exit 2; }
d=$(mktemp -d /tmp/r45-nc-int.XXXX)
pid=""
trap '[ -n "$pid" ] && kill "$pid" 2>/dev/null || true; rm -rf "$d"' EXIT
bash "$QA/prep.sh" "$d/instance" >/dev/null
python3 - "$GF_ZIP" "$d/instance/nextcloud/apps/groupfolders" <<'PY'
import sys,zipfile,shutil
z=zipfile.ZipFile(sys.argv[1]); z.extractall(sys.argv[2]+"-x")
import pathlib
src=next(pathlib.Path(sys.argv[2]+"-x").glob("*/appinfo")).parent
shutil.move(str(src),sys.argv[2])
PY
cd "$d/instance/nextcloud"
php=../php
$php occ maintenance:install --database=sqlite --admin-user=admin --admin-pass="$(openssl rand -hex 16)" --data-dir="$d/data" >/dev/null 2>&1
$php occ app:enable groupfolders >/dev/null
$php occ config:system:set trusted_domains 0 --value=127.0.0.1 >/dev/null
port=$(python3 - <<'PY'
import socket
s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()
PY
)
$php occ config:system:set overwrite.cli.url --value="http://127.0.0.1:$port" >/dev/null
p=$(openssl rand -hex 16)
for u in s1 s2 teacher admin2 platform; do OC_PASS="$p" $php occ user:add --password-from-env "$u" >/dev/null; done
for g in thesis-s1 thesis-s2 lab-teachers; do $php occ group:add "$g" >/dev/null; done
$php occ group:adduser thesis-s1 s1 >/dev/null; $php occ group:adduser thesis-s2 s2 >/dev/null
$php occ group:adduser lab-teachers teacher >/dev/null; $php occ group:adduser lab-teachers admin2 >/dev/null
$php occ groupfolders:create thesis-s1 >/dev/null; $php occ groupfolders:create thesis-s2 >/dev/null
$php occ groupfolders:group 1 thesis-s1 write; $php occ groupfolders:group 2 thesis-s2 write
$php occ groupfolders:group 1 lab-teachers; $php occ groupfolders:group 2 lab-teachers
cp "$QA/router.php" router.php
nohup ../php -S "127.0.0.1:$port" router.php >"$d/server.log" 2>&1 & pid=$!
for _ in $(seq 1 30); do curl -fsS --max-time 2 "http://127.0.0.1:$port/status.php" >/dev/null 2>&1 && break; sleep .3; done
base="http://127.0.0.1:$port/remote.php/dav/files"
curl -fsS -u "s1:$p" -X PUT --data-binary one -o /dev/null "$base/s1/thesis-s1/a.pdf"
test "$(curl -sS -u s1:$p -X PROPFIND -H 'Depth: 1' "$base/s1/" | grep -c 'thesis-s2')" = 0
curl -fsS -u "s2:$p" -X PUT --data-binary two -o /dev/null "$base/s2/thesis-s2/b.pdf"
test "$(curl -sS -u teacher:$p -o /dev/null -w '%{http_code}' "$base/teacher/thesis-s1/a.pdf")" = 200
test "$(curl -sS -u teacher:$p -o /dev/null -w '%{http_code}' "$base/teacher/thesis-s2/b.pdf")" = 200
test "$(curl -sS -u platform:$p -X PROPFIND -H 'Depth: 0' "$base/platform/" | grep -c 'thesis-')" = 0
test "$(curl -sS -u s2:$p -o /dev/null -w '%{http_code}' "$base/s2/thesis-s1/a.pdf")" = 404
test "$(curl -sS -u s1:$p -X DELETE -o /dev/null -w '%{http_code}' "$base/s1/thesis-s1/a.pdf")" = 403
receive="$d/receive"
python3 "$HERE/nextcloud_thesis.py" --base "http://127.0.0.1:$port" --teacher teacher --password-file <(printf %s "$p") --owner s1 --receive-root "$receive" | grep -q queued_for_watcher
test -f "$receive/s1/a.pdf"
python3 "$HERE/nextcloud_thesis.py" --base "http://127.0.0.1:$port" --teacher teacher --password-file <(printf %s "$p") --owner s1 --receive-root "$receive" | grep -q duplicate
curl -fsS -u "s1:$p" -X PUT --data-binary two -o /dev/null "$base/s1/thesis-s1/b.pdf"
python3 "$HERE/nextcloud_thesis.py" --base "http://127.0.0.1:$port" --teacher teacher --password-file <(printf %s "$p") --owner s1 --receive-root "$receive" | grep -q conflict
test ! -e "$receive/s1/b.pdf"
echo "R45 Nextcloud integration PASS: 34.0.6 + groupfolders 22.0.7, WebDAV/isolated archive"
