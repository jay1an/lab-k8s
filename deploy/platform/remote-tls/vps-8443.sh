#!/bin/sh
# Conditional VPS 8443 handshake triage. Run only when external evidence says 8443 blocks.
# Normal client side; VPS-local commands are printed for the coordinator's authorized shell.
set -eu
HOST=${1:-hs.apple1ab.site}; SNI=${2:-$HOST}; PORT=8443
echo "== normal client =="
getent hosts "$HOST" || true
timeout 5 sh -c "echo > /dev/tcp/$HOST/$PORT" 2>&1 && echo tcp=ok || echo tcp=fail
timeout 10 openssl s_client -connect "$HOST:$PORT" -servername "$SNI" </dev/null 2>&1 | grep -E 'CONNECTED|subject=|issuer=|Verify return|alert|error' | head -10
timeout 10 curl --noproxy '*' -sS -o /dev/null -w 'curl_http=%{http_code} tls=%{ssl_verify_result}\n' "https://$HOST:$PORT/health" 2>&1 || true
echo "== VPS local (run on the VPS, not here) =="
cat <<'LOCAL'
ss -ltnp | grep ':8443'
curl -sS -o /dev/null -w '%{http_code}\n' https://127.0.0.1:8443/health
openssl s_client -connect 127.0.0.1:8443 -servername <sni> </dev/null 2>&1 | tail -20
journalctl -u <vps-service> --since -10min --no-pager | tail -50
LOCAL
