#!/usr/bin/env bash
# Run from the Runtime worker or central checkout. Both share the Git object store.
set -euo pipefail
qa="$(cd "$(dirname "$0")" && pwd)"
runtime="$(git rev-parse --verify "${1:-HEAD}^{commit}")"
central="$(git rev-parse --verify "${2:-850df025}^{commit}")"
failed=0
run_check() {
  local name=$1
  shift
  if "$@"; then
    printf 'PASS %s\n' "$name"
  else
    printf 'FAIL %s\n' "$name" >&2
    failed=1
  fi
}
run_check collector "$qa/check.sh" collector "$runtime"
run_check results "$qa/check.sh" results "$runtime"
run_check home "$qa/check.sh" home "$runtime"
run_check replay "$qa/check.sh" replay "$runtime" "$central"
run_check joint python3 -B "$qa/joint.py" "$central" "$runtime" "$central"
exit "$failed"
