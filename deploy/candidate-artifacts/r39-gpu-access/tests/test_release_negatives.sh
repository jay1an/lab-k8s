#!/bin/sh
# Negative target tests are expected to fail; this wrapper verifies the build stops.
set -eu
cd "$(dirname "$0")/.."
export TF_CLI_CONFIG_FILE="${TF_CLI_CONFIG_FILE:-/tmp/tfrc-r39}"
for f in tests/negative_*.tftest.hcl; do
  if terraform test -filter="$f" -no-color >/tmp/r39-negative.log 2>&1; then
    echo "UNEXPECTED PASS: $f" >&2
    exit 1
  fi
  echo "rejected as expected: $f"
done
