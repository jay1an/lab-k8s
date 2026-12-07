#!/bin/sh
# Require the intended Policy refusal rather than an unrelated test failure.
set -eu
cd "$(dirname "$0")/.."
review_log=$(mktemp)
trap 'rm -f "$review_log"' EXIT
for f in tests/negative_*.tftest.hcl; do
  if terraform test -filter="$f" -no-color >"$review_log" 2>&1; then
    echo "UNEXPECTED PASS: $f" >&2
    exit 1
  fi
  case "$f" in
    *negative_incomplete*) expected='Lab policy returned an incomplete admission result.' ;;
    *) expected='Lab policy did not admit this workspace build.' ;;
  esac
  if ! grep -Fq "$expected" "$review_log"; then
    cat "$review_log" >&2
    exit 1
  fi
  echo "rejected as expected: $f"
done
