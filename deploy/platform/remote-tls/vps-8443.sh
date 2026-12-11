#!/bin/sh
# Run the client check only if the VPN control plane blocks remote access.
set -eu
HOST=hs.apple1ab.site
PORT=8443
printf '%s\n' '== normal client =='
getent hosts "$HOST" || true
if python3 - "$HOST" "$PORT" <<'PY'
import socket
import sys

try:
    with socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=5):
        pass
except OSError as error:
    raise SystemExit(f"tcp=fail: {error}")
PY
then
    echo tcp=ok
fi
timeout 10 openssl s_client -connect "$HOST:$PORT" -servername "$HOST" \
    -verify_hostname "$HOST" -verify_return_error </dev/null 2>&1 |
    grep -E 'CONNECTED|subject=|issuer=|Verify return|alert|error' | head -10
timeout 10 curl -q --noproxy '*' -sS -o /dev/null \
    -w 'curl_http=%{http_code} tls=%{ssl_verify_result}\n' "https://$HOST:$PORT/health" 2>&1 || true
printf '%s\n' '== VPS local (run on the VPS, not here) =='
cat <<'LOCAL'
ss -ltnp 'sport = :8443'
curl -q --noproxy '*' -sS --max-time 10 --resolve hs.apple1ab.site:8443:127.0.0.1 \
  -o /dev/null -w '%{http_code}\n' https://hs.apple1ab.site:8443/health
openssl s_client -connect 127.0.0.1:8443 -servername hs.apple1ab.site \
  -verify_hostname hs.apple1ab.site -verify_return_error </dev/null 2>&1 | tail -20
LOCAL
