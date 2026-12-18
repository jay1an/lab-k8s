#!/bin/bash
# Each input is a committed local candidate. Leave the central tree untouched.
set -euo pipefail
cd "$(dirname "$0")/../../.."
review=$PWD/scripts/review/r49/joint.py
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
worker() {
    git -C "../worktrees/$1" archive HEAD "$2" | tar xf - -C "$tmp"
}
worker w1-platform-storage deploy/platform/exchange
worker w2-round6-auth-evidence deploy/coder-candidate/r49/identity
worker w3-round6-joint deploy/coder-candidate/r49/access
cd "$tmp"
python3 -IB "$review" "$@"
