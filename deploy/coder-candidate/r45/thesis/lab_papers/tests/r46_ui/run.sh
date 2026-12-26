#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../../../../../.." && pwd)"
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$(cd "$HERE/../.." && pwd)"
PHP_BIN="${PHP_BIN:-}"
if [ -z "$PHP_BIN" ]; then
  if command -v php >/dev/null 2>&1; then PHP_BIN="$(command -v php)";
  elif [ -x /home/jay1an/coder/development/target/review-r45.Q8MXYK2w/php ]; then PHP_BIN=/home/jay1an/coder/development/target/review-r45.Q8MXYK2w/php;
  fi
fi
NODE_BIN="${NODE_BIN:-}"
if [ -z "$NODE_BIN" ]; then
  if [ -x "$ROOT/../tools/bin/node" ]; then NODE_BIN="$ROOT/../tools/bin/node";
  elif [ -x /home/jay1an/coder/tools/bin/node ]; then NODE_BIN=/home/jay1an/coder/tools/bin/node;
  elif command -v node >/dev/null 2>&1; then NODE_BIN="$(command -v node)";
  fi
fi
if [ -z "$PHP_BIN" ] || [ -z "$NODE_BIN" ]; then echo "php and node are required for R46 UI checks" >&2; exit 2; fi
"$PHP_BIN" -l "$APP/templates/workspace.php"
"$PHP_BIN" -l "$ROOT/deploy/platform/nextcloud/portal_link/lib/AppInfo/Application.php"
for file in "$APP"/js/r46/*.js; do "$NODE_BIN" --check "$file"; done
"$NODE_BIN" "$HERE/ui.test.mjs"
"$NODE_BIN" --test "$HERE/uploads.test.mjs"
python3 "$HERE/real.py"
echo "R46 UI run.sh PASS"
