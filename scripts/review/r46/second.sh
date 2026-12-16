#!/usr/bin/env bash
# Replay the second R46 review with pinned deltas, never using a live Nextcloud.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
export C=$(cd "$here/../../.." && pwd)
export QA="$C/target/review-r45.Q8MXYK2w"
export NODE_PATH="$C/target/sso-browser.VJsZ5H3b/node_modules"
export PATH="$C/../tools/bin:$PATH"
export A=deploy/coder-candidate/r45/thesis/lab_papers
cd "$C"
tmp=$(mktemp -d /tmp/r46-replay.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
export GIT_INDEX_FILE="$tmp/index"
git read-tree 279bbfe3
w1=$(git rev-parse --verify --end-of-options "${W1_REF:-9eca448a}^{commit}")
w2=$(git rev-parse --verify --end-of-options "${W2_REF:-e70e11a9}^{commit}")
w4=$(git rev-parse --verify --end-of-options "${W4_REF:-dcf1286d}^{commit}")
for delta in 7034a309..977de1d5 "0b5dd6c7..$w1" "04fe63b2..$w2" "183e14c4..$w4"; do
    git diff --binary "$delta" | git apply --cached --3way
done
git ls-files -z deploy/coder-candidate/r45/thesis deploy/platform/nextcloud | git checkout-index --prefix="$tmp/" -z --stdin
unset GIT_INDEX_FILE
cd "$tmp"
python3 -IB "$here/second.py"
