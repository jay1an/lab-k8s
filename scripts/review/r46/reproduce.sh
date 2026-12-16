#!/usr/bin/env bash
# Replay the first R46 review with pinned deltas, never using a live Nextcloud.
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
git read-tree 765b86cb
for delta in 7034a309..3f93af87 0b5dd6c7..2e6ff2ae 04fe63b2..4e01e8c0 183e14c4..593e3e67; do
    git diff --binary "$delta" | git apply --cached --3way
done
git ls-files -z deploy/coder-candidate/r45/thesis deploy/platform/nextcloud | git checkout-index --prefix="$tmp/" -z --stdin
unset GIT_INDEX_FILE
cd "$tmp"
python3 -IB "$here/joint.py"
