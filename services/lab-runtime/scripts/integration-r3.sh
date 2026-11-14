#!/bin/sh
# Round-3 cross-module test: the real lab-policy service from THIS ref, both
# listeners, role bearer tokens, and a real PostgreSQL database.
#
# Owners: everything runs as an ordinary user; the database is created fresh per
# run with a random name and is dropped only if this script created it. No root,
# no system service, no cluster write.
#
# Exit code is the test's exit code: no pipes hide a failure.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../.." && pwd)
cd "$root"

PG_BIN=${PG_BIN:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin}
PG_LIB=${PG_LIB:-/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu}
export LD_LIBRARY_PATH="$PG_LIB"
PORT=${PORT:-55432}
GO=${GO:-/home/jay1an/coder/tools/go/bin/go}

RUN_ID=$(date +%s)-$$
DB="labpolicy_w3_r3_$(printf '%s' "$RUN_ID" | tr -d '-')"
PUBLIC_LISTEN=${PUBLIC_LISTEN:-127.0.0.1:18099}
INTERNAL_LISTEN=${INTERNAL_LISTEN:-127.0.0.1:18100}
CODER_URL=${CODER_URL:-http://127.0.0.1:18101}

RUNTIME_TOKEN="rt-$(head -c 24 /dev/urandom | base64 | tr -d '=+/' | cut -c1-32)"
STORAGE_TOKEN="st-$(head -c 24 /dev/urandom | base64 | tr -d '=+/' | cut -c1-32)"
PROVISIONER_TOKEN="pt-$(head -c 24 /dev/urandom | base64 | tr -d '=+/' | cut -c1-32)"
CODER_TOKEN="ct-$(head -c 24 /dev/urandom | base64 | tr -d '=+/' | cut -c1-32)"

mkdir -p target
log=target/lab-policy-r3.log
bin=target/lab-policy-r3
pid=""
coder_pid=""
created=false

cleanup() {
  [ -n "$pid" ] && kill "$pid" 2>/dev/null || true
  [ -n "$coder_pid" ] && kill "$coder_pid" 2>/dev/null || true
  # Only the database this script created is removed.
  if [ "$created" = true ]; then
    "$PG_BIN/dropdb" -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT INT TERM

echo "== build lab-policy from this ref =="
GOPROXY=off GOFLAGS=-mod=mod "$GO" -C services/lab-policy build -o "$root/$bin" ./cmd/lab-policy

echo "== create database $DB =="
"$PG_BIN/createdb" -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB"
created=true

echo "== start stub Coder API (only /healthz is used by runtime tests) =="
python3 - "$CODER_URL" <<'PY' &
import http.server, socketserver, sys, json
from urllib.parse import urlparse
addr = urlparse(sys.argv[1])
host, port = addr.hostname, addr.port
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/v2/users/me":
            body = json.dumps({"id": "11111111-1111-4111-8111-111111111111",
                               "username": "alice", "email": "alice@example.invalid"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            return
        self.send_response(404); self.end_headers()
    def log_message(self, *args):
        pass
socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer((host, int(port)), H) as httpd:
    httpd.serve_forever()
PY
coder_pid=$!

echo "== start lab-policy (public $PUBLIC_LISTEN, internal $INTERNAL_LISTEN) =="
LAB_POLICY_DATABASE_URL="postgres://labpolicy@127.0.0.1:$PORT/$DB?sslmode=disable" \
LAB_POLICY_CODER_URL="$CODER_URL" \
LAB_POLICY_CODER_TOKEN="$CODER_TOKEN" \
LAB_POLICY_SERVICE_TOKENS="runtime:$RUNTIME_TOKEN,storage:$STORAGE_TOKEN,provisioner:$PROVISIONER_TOKEN" \
LAB_POLICY_CSRF_KEY="isolated-w3-test-csrf-key-not-production" \
LAB_POLICY_ALLOWED_ORIGINS="http://$PUBLIC_LISTEN" \
LAB_POLICY_PUBLIC_LISTEN="$PUBLIC_LISTEN" \
LAB_POLICY_INTERNAL_LISTEN="$INTERNAL_LISTEN" \
"$bin" >"$log" 2>&1 &
pid=$!

i=0
while [ $i -lt 60 ]; do
  curl -fsS "http://$PUBLIC_LISTEN/healthz" >/dev/null 2>&1 && \
  curl -fsS -H "Authorization: Bearer $RUNTIME_TOKEN" "http://$INTERNAL_LISTEN/internal/v1/debug/healthz" >/dev/null 2>&1 && break
  i=$((i+1)); sleep 0.25
done
if [ $i -ge 60 ]; then
  echo "lab-policy did not become healthy" >&2
  tail -20 "$log" >&2
  exit 1
fi

echo "== seed one account (W1 home provisioning is not run in user space) =="
"$PG_BIN/psql" -h 127.0.0.1 -p "$PORT" -U labpolicy -d "$DB" -q -v ON_ERROR_STOP=1 <<SQL
INSERT INTO resource_pools (id, display_name) VALUES ('cpu','CPU Pool') ON CONFLICT DO NOTHING;
INSERT INTO subjects (coder_user_id, username, display_name)
  VALUES ('11111111-1111-4111-8111-111111111111','alice','Alice') ON CONFLICT DO NOTHING;
INSERT INTO budgets (coder_user_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, max_workspaces, scratch_bytes, home_bytes)
  VALUES ('11111111-1111-4111-8111-111111111111', 8000, 34359738368, 0, 0, 2, 0, 0)
  ON CONFLICT (coder_user_id) DO UPDATE SET cpu_millicores=8000, memory_bytes=34359738368, max_workspaces=2;
INSERT INTO ledger (coder_user_id) VALUES ('11111111-1111-4111-8111-111111111111') ON CONFLICT DO NOTHING;
INSERT INTO homes (coder_user_id, status) VALUES ('11111111-1111-4111-8111-111111111111','NOT_CONFIGURED')
  ON CONFLICT (coder_user_id) DO NOTHING;
SQL

echo "== run W3 integration tests against the real v1.1 service =="
cd services/lab-runtime
LAB_POLICY_INTERNAL_URL="http://$INTERNAL_LISTEN" \
LAB_POLICY_PUBLIC_URL="http://$PUBLIC_LISTEN" \
LAB_POLICY_RUNTIME_TOKEN="$RUNTIME_TOKEN" \
LAB_POLICY_STORAGE_TOKEN="$STORAGE_TOKEN" \
GOPROXY=off "$GO" test -tags=integration -count=1 -v ./internal/policy/
status=$?
cd "$root"
exit $status
