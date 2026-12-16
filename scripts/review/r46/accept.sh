#!/usr/bin/env bash
# Test one committed tree, without rebuilding it from historical worker refs.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
export C=$(cd "$here/../../.." && pwd)
export QA="$C/target/review-r45.Q8MXYK2w"
export NODE_PATH="$C/target/sso-browser.VJsZ5H3b/node_modules"
export PATH="$C/../tools/bin:$PATH"
export A=deploy/coder-candidate/r45/thesis/lab_papers
export R46_ROUND=3 R46_AUDIT=1
ref=$(git -C "$C" rev-parse --verify HEAD)
tmp=$(mktemp -d /tmp/r46-accept.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
echo "Testing joint R46 source $ref"
git -C "$C" archive "$ref" deploy/coder-candidate/r45/thesis deploy/platform/nextcloud scripts/review/r46 | tar -xf - -C "$tmp"
cd "$tmp"
export C="$tmp"
python3 -IBu scripts/review/r46/second.py
