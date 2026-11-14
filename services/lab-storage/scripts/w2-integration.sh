#!/bin/sh
# Cross-module W1<->W2 round trip: real lab-policy service + real PostgreSQL,
# driven by W1's real Python runner. Kubernetes and the filesystem quota are
# explicit fakes; nothing is installed and no cluster is touched.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../.." && pwd)
cd "$root"

PG_BIN=${PG_BIN:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin}
PG_LIB=${PG_LIB:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu}
export LD_LIBRARY_PATH="$PG_LIB"
PORT=${PORT:-55432}
DB="labpolicy_w1r3_$(date +%s)_$$"
PUBLIC=${PUBLIC:-127.0.0.1:18100}
INTERNAL=${INTERNAL:-127.0.0.1:18101}
GO=${GO:-/home/jay1an/coder/tools/go/bin/go}
TOKEN=${TOKEN:-w1-round3-storage-token-0123456789abcdef}

mkdir -p target
bin=target/lab-policy-w1r3
log=target/lab-policy-w1r3.log

echo "== build lab-policy (W2, current ref) =="
GOPROXY=off GOFLAGS=-mod=mod "$GO" -C services/lab-policy build -o "$root/$bin" ./cmd/lab-policy

created=false
pid=""
cleanup() {
  [ -z "$pid" ] || kill "$pid" 2>/dev/null || true
  if [ "$created" = true ]; then
    "$PG_BIN/dropdb" -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT INT TERM
echo "== create isolated database $DB =="
"$PG_BIN/createdb" -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB"
created=true

echo "== start lab-policy =="
LAB_POLICY_DATABASE_URL="postgres://labpolicy@127.0.0.1:$PORT/$DB?sslmode=disable" \
LAB_POLICY_CODER_URL="http://127.0.0.1:9" \
LAB_POLICY_CODER_TOKEN="integration-coder-token-000000000000" \
LAB_POLICY_SERVICE_TOKENS="runtime:runtime-token-000000000000000000,storage:$TOKEN,provisioner:provisioner-token-0000000000000" \
LAB_POLICY_CSRF_KEY="isolated-w1-test-csrf-key-not-production" \
LAB_POLICY_ALLOWED_ORIGINS="http://$PUBLIC" \
LAB_POLICY_PUBLIC_LISTEN="$PUBLIC" \
LAB_POLICY_INTERNAL_LISTEN="$INTERNAL" \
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
  i=$((i + 1)); sleep 0.2
done
if [ $i -ge 100 ]; then
  echo "lab-policy did not start; last log lines:" >&2
  tail -20 "$log" >&2
  exit 1
fi

USER1=585608ca-cffb-4ccd-a426-cec3c4d5dd6e
USER2=11111111-1111-4111-8111-111111111111
USER3=22222222-2222-4222-8222-222222222222
TASK1=aaaaaaaa-0000-4000-8000-000000000001
TASK2=aaaaaaaa-0000-4000-8000-000000000002
TASK3=aaaaaaaa-0000-4000-8000-000000000003
echo "== seed subjects, homes and storage tasks =="
"$PG_BIN/psql" -h 127.0.0.1 -p "$PORT" -U labpolicy -d "$DB" -q -v ON_ERROR_STOP=1 <<SQL
INSERT INTO subjects (coder_user_id, username, display_name) VALUES
  ('$USER1','alice','Alice'), ('$USER2','bob','Bob'), ('$USER3','carol','Carol')
  ON CONFLICT DO NOTHING;
INSERT INTO homes (coder_user_id, status, hard_limit_bytes, enforce, backend_kind) VALUES
  ('$USER1','PROVISIONING',0,'','nfs'), ('$USER2','PROVISIONING',0,'','nfs'), ('$USER3','PROVISIONING',0,'','nfs')
  ON CONFLICT DO NOTHING;
INSERT INTO storage_tasks (task_id, coder_user_id, namespace, quota_bytes, status, attempt, lease_until, created_at) VALUES
  ('$TASK1','$USER1','coder-u-585608ca-cffb-4ccd-a426-cec3c4d5dd6e',33554432,'PENDING',0,NULL,now() - interval '30 seconds')
  ON CONFLICT DO NOTHING;
SQL

echo "== run W1 runner against real W2 =="
LAB_POLICY_INTERNAL_URL="http://$INTERNAL" LAB_POLICY_STORAGE_TOKEN="$TOKEN" \
TASK1="$TASK1" TASK2="$TASK2" TASK3="$TASK3" \
USER1="$USER1" USER2="$USER2" USER3="$USER3" \
PG_BIN="$PG_BIN" PG_PORT="$PORT" PG_DB="$DB" \
python3 services/lab-storage/tests/integration_w2.py

echo "== done =="
