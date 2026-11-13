#!/bin/sh
# Round-2 cross-module test: real lab-policy service + real PostgreSQL.
#
# Everything runs as an ordinary user: a user-space PostgreSQL cluster on
# loopback, a lab-policy binary built from this repository, and W3's policy
# client driving it over HTTP with W2's signed service envelope.
#
# Not a cluster e2e: Kubernetes is faked. No sudo, no system service, no
# cluster write.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../.." && pwd)
cd "$root"

PG_BIN=${PG_BIN:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin}
PG_LIB=${PG_LIB:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu}
export LD_LIBRARY_PATH="$PG_LIB"
PORT=${PORT:-55432}
DB=${DB:-labpolicy_w3r2}
LISTEN=${LISTEN:-127.0.0.1:18099}
SECRET=${SECRET:-w3-round2-integration-secret-0123456789abcdef}
GO=${GO:-/home/jay1an/coder/tools/go/bin/go}

mkdir -p target
log=target/lab-policy-r2.log
bin=target/lab-policy-r2

echo "== build lab-policy (W2) =="
GOPROXY=off GOFLAGS=-mod=mod "$GO" -C services/lab-policy build -o "$root/$bin" ./cmd/lab-policy

echo "== reset database $DB =="
"$PG_BIN/psql" -h 127.0.0.1 -p "$PORT" -U labpolicy -d postgres -q \
  -c "DROP DATABASE IF EXISTS $DB" -c "CREATE DATABASE $DB"

echo "== start lab-policy on $LISTEN =="
LAB_POLICY_DATABASE_URL="postgres://labpolicy@127.0.0.1:$PORT/$DB?sslmode=disable" \
LAB_POLICY_BRIDGE_SECRET="$SECRET" \
LAB_POLICY_LISTEN="$LISTEN" \
"$bin" >"$log" 2>&1 &
pid=$!
trap 'kill $pid 2>/dev/null || true' EXIT INT TERM

i=0
while [ $i -lt 50 ]; do
  if curl -fsS "http://$LISTEN/api/v2/lab/platform/meta" >/dev/null 2>&1; then break; fi
  i=$((i+1)); sleep 0.2
done
if [ $i -ge 50 ]; then
  echo "lab-policy did not start; last log lines:" >&2
  tail -20 "$log" >&2
  exit 1
fi

# Fixture seed for the cross-module path. A READY home is normally produced by
# W1's provisioning task; that task is a root-level executor and is not run here,
# so the row is seeded directly to exercise W3's allow path. The "no home yet"
# path is still tested against a fresh subject created through /me.
BOB=22222222-2222-4222-8222-222222222222
TMPL=11111111-1111-4111-8111-111111111111
echo "== seed fixtures (template allowance, READY home for $BOB) =="
"$PG_BIN/psql" -h 127.0.0.1 -p "$PORT" -U labpolicy -d "$DB" -q -v ON_ERROR_STOP=1 <<SQL
INSERT INTO resource_pools (id, display_name) VALUES ('cpu','CPU Pool') ON CONFLICT DO NOTHING;
INSERT INTO pool_templates (template_id, pool_id) VALUES ('$TMPL','cpu') ON CONFLICT DO NOTHING;
INSERT INTO subjects (coder_user_id, username, display_name) VALUES ('$BOB','bob','Bob') ON CONFLICT DO NOTHING;
INSERT INTO budgets (coder_user_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, max_workspaces, scratch_bytes, home_bytes)
  VALUES ('$BOB', 8000, 34359738368, 0, 0, 2, 0, 0) ON CONFLICT (coder_user_id) DO UPDATE
  SET cpu_millicores=8000, memory_bytes=34359738368, max_workspaces=2;
INSERT INTO ledger (coder_user_id) VALUES ('$BOB') ON CONFLICT DO NOTHING;
INSERT INTO homes (coder_user_id, status, hard_limit_bytes, enforce, backend_kind) VALUES ('$BOB','READY',10737418240,'ext4-project','nfs')
  ON CONFLICT (coder_user_id) DO UPDATE SET status='READY', hard_limit_bytes=10737418240;
SQL

echo "== run W3 integration tests =="
(cd services/lab-runtime && \
  LAB_POLICY_URL="http://$LISTEN" LAB_POLICY_SECRET="$SECRET" \
  GOPROXY=off "$GO" test -tags=integration -count=1 -v ./internal/policy/ 2>&1 | tail -40)

echo "== done =="
