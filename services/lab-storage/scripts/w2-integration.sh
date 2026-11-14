#!/bin/sh
# Round-four end-to-end: real lab-policy + real PostgreSQL + real W1 runner.
# Public session -> admin Home request -> Runtime NamespaceReady -> claim ->
# execute -> report -> public Home Ready. Kubernetes/quota are explicit fakes.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../.." && pwd)
cd "$root"

PG_BIN=${PG_BIN:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin}
PG_LIB=${PG_LIB:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu}
export LD_LIBRARY_PATH="$PG_LIB"
PORT=${PORT:-55432}
DB=labpolicy_w1r4_$(date +%s)_$$
PUBLIC=${PUBLIC:-127.0.0.1:18110}
INTERNAL=${INTERNAL:-127.0.0.1:18111}
CODER=${CODER:-127.0.0.1:18112}
GO=${GO:-/home/jay1an/coder/tools/go/bin/go}
TEST_ADMIN=66666666-6666-4666-8666-666666666666
TEST_MEMBER=77777777-7777-4777-8777-777777777777
TEST_MEMBER2=88888888-8888-4888-8888-888888888888
STORE=${STORE:-w1-round4-storage-token-0123456789ab}
RUNTIME=${RUNTIME:-w1-round4-runtime-token-0123456789ab}

mkdir -p target
bin=target/lab-policy-w1r4
log=target/lab-policy-w1r4.log
review_storage_dir=$(mktemp -d /tmp/lab-review-XXXXXXXX)
export LAB_REVIEW_STORAGE_DIR="$review_storage_dir"

"$PG_BIN/createdb" -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB"
cleanup() {
  kill ${cpid:-} ${pid:-} 2>/dev/null || true
  "$PG_BIN/dropdb" -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB" >/dev/null 2>&1 || true
  python3 - "$review_storage_dir" <<'PY'
import shutil, sys
shutil.rmtree(sys.argv[1])
PY
}
trap cleanup EXIT INT TERM

echo "== build lab-policy (W2, current ref) =="
GOPROXY=off GOFLAGS=-mod=mod "$GO" -C services/lab-policy build -o "$root/$bin" ./cmd/lab-policy

python3 services/lab-storage/tests/fake_coder.py \
  "{\"admin-session\":\"$TEST_ADMIN\",\"user-session\":\"$TEST_MEMBER\",\"user2-session\":\"$TEST_MEMBER2\"}" "${CODER##*:}" &
cpid=$!
sleep 0.5

LAB_POLICY_DATABASE_URL="postgres://labpolicy@127.0.0.1:$PORT/$DB?sslmode=disable" \
LAB_POLICY_CODER_URL="http://$CODER" \
LAB_POLICY_CODER_TOKEN="integration-coder-token-000000000000" \
LAB_POLICY_BOOTSTRAP_ADMIN="$TEST_ADMIN" \
LAB_POLICY_CSRF_KEY="w1-round4-csrf-key-0123456789abcdef" \
LAB_POLICY_ALLOWED_ORIGINS="https://lab.example" \
LAB_POLICY_SERVICE_TOKENS="runtime:$RUNTIME,storage:$STORE,provisioner:provisioner-token-0000000000000" \
LAB_POLICY_PUBLIC_LISTEN="$PUBLIC" LAB_POLICY_INTERNAL_LISTEN="$INTERNAL" \
"$root/$bin" >"$log" 2>&1 &
pid=$!

i=0
while [ $i -lt 100 ]; do
  if python3 - "$INTERNAL" <<'PY'
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
socket.create_connection((host, int(port)), timeout=0.2).close()
PY
  then break; fi
  i=$((i+1)); sleep 0.2
done
[ $i -lt 100 ] || { echo "lab-policy did not start"; tail -20 "$log"; exit 1; }

LAB_POLICY_PUBLIC_URL="http://$PUBLIC/api/v2/lab/platform" \
LAB_POLICY_INTERNAL_URL="http://$INTERNAL" \
LAB_POLICY_STORAGE_TOKEN="$STORE" LAB_POLICY_RUNTIME_TOKEN="$RUNTIME" \
ADMIN_ID="$TEST_ADMIN" USER_ID="$TEST_MEMBER" USER2_ID="$TEST_MEMBER2" \
PG_BIN="$PG_BIN" PG_PORT="$PORT" PG_DB="$DB" \
python3 services/lab-storage/tests/integration_full.py

if [ "${LAB_REVIEW_RUNTIME:-0}" = 1 ]; then
  "$PG_BIN/psql" -h 127.0.0.1 -p "$PORT" -U labpolicy -d "$DB" -q -v ON_ERROR_STOP=1 \
    -f services/lab-policy/deploy/seed.example.sql
  "$GO" -C services/lab-policy build -o "$root/target/lab-policy-helper-review" ./cmd/lab-policy-helper
  LAB_POLICY_PUBLIC_URL="http://$PUBLIC/api/v2/lab/platform" \
  LAB_POLICY_INTERNAL_URL="http://$INTERNAL" LAB_POLICY_RUNTIME_TOKEN="$RUNTIME" \
  LAB_POLICY_STORAGE_TOKEN="$STORE" \
  LAB_REVIEW_OWNER_ID="$TEST_MEMBER2" LAB_REVIEW_ROOT="$root" \
  LAB_POLICY_HELPER_BIN="$root/target/lab-policy-helper-review" \
  PG_BIN="$PG_BIN" PG_PORT="$PORT" PG_DB="$DB" \
  GOPROXY=off "$GO" -C services/lab-runtime test -tags=integration -count=1 -run TestIntegratedLabLifecycle -v ./internal/controller
fi
