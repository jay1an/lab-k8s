#!/bin/sh
# 用用户态 nginx 二进制验证与发布相同的布局/配置（不安装系统包、不监听公网）。
#   NGINX_BIN=/path/to/nginx sh deploy/lab-portal-candidate/scripts/test-nginx.sh [dist] [port]
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO=$(CDPATH= cd -- "$HERE/../../.." && pwd)
NGINX_BIN=${NGINX_BIN:?set NGINX_BIN to an extracted nginx executable}
DIST=${1:-$REPO/web/lab-portal/dist}
PORT=${2:-18080}

[ -f "$DIST/index.html" ] || { echo "missing dist: $DIST" >&2; exit 1; }

TMP=$(mktemp -d "${TMPDIR:-/tmp}/lab-portal-nginx-XXXXXX")
cleanup() { [ -f "$TMP/nginx.pid" ] && kill "$(cat "$TMP/nginx.pid")" 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT INT TERM

mkdir -p "$TMP/html"
cp -a "$DIST"/. "$TMP/html"/

sed \
  -e 's#include /etc/nginx/mime.types;#types { text/html html; text/javascript js; application/json json; text/css css; image/svg+xml svg; }#' \
  -e "s#listen 8080;#listen 127.0.0.1:$PORT;#" \
  -e "s#/tmp/#$TMP/#g" \
  -e "s#/dev/stderr#$TMP/error.log#g" \
  -e "s#/dev/stdout#$TMP/access.log#g" \
  "$REPO/deploy/lab-portal-candidate/nginx.conf" > "$TMP/nginx.conf"

"$NGINX_BIN" -p "$TMP" -c "$TMP/nginx.conf" -g 'daemon off; master_process off;' >/dev/null 2>&1 &
for _ in $(seq 1 50); do
  if curl -fsS -o /dev/null "http://127.0.0.1:$PORT/healthz" 2>/dev/null; then break; fi
  sleep 0.1
done

fail=0
check() {
  want=$1; url=$2; header=${3:-}
  got=$(curl -sS -o /dev/null -D "$TMP/headers" -w '%{http_code}' "http://127.0.0.1:$PORT$url" || true)
  printf '%-34s %s (want %s)\n' "$url" "$got" "$want"
  [ "$got" = "$want" ] || fail=1
  if [ -n "$header" ]; then
    grep -qi "$header" "$TMP/headers" || { echo "missing header $header on $url" >&2; fail=1; }
  fi
}

ASSET=$(find "$DIST/assets" -name '*.js' | head -1 | xargs -n1 basename)
check 200 /healthz
check 200 /lab/
check 200 /lab/resources
check 200 "/lab/assets/$ASSET" 'immutable'
check 404 /lab/missing.js
check 404 /
check 404 /index.html
check 200 /lab/ 'no-store'

if [ "$fail" -ne 0 ]; then
  echo "nginx layout test FAILED" >&2
  tail -20 "$TMP/error.log" >&2 || true
  exit 1
fi
echo "nginx layout test OK (root=$TMP/html, port=$PORT)"
