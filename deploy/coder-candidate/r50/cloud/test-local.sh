#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export PATH="/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:${PATH}"
export GOPROXY=off
export GOTOOLCHAIN=local
export PYTHONDONTWRITEBYTECODE=1

C=${C:-/home/jay1an/coder/development}
QA_DIR="$C/target/review-r45.Q8MXYK2w"

need() {
  local name=$1
  shift
  if ! "$@" >/dev/null 2>&1; then
    echo "missing dependency: $name" >&2
    exit 2
  fi
}

need "go" command -v go
need "python3" python3 -c 'import sys; sys.exit(0)'
need "PyYAML" python3 -c 'import yaml'
need "requests" python3 -c 'import requests'
need "openssl" openssl version
need "curl" curl --version
if [ ! -f "$QA_DIR/prep.sh" ]; then
  echo "missing isolated Nextcloud fixture: $QA_DIR/prep.sh" >&2
  exit 2
fi
if [ ! -f "$C/deploy/platform/nextcloud/library/integration_test.py" ]; then
  echo "missing central Nextcloud fixture helper" >&2
  exit 2
fi

mkdir -p bin
cleanup() {
  rm -f "$PWD/bin/exchange-dav"
  rmdir "$PWD/bin" 2>/dev/null || true
}
trap cleanup EXIT
go test ./... -count=1
CGO_ENABLED=0 go build -trimpath -o bin/exchange-dav ./cmd/exchange-dav

export W4_EXCHANGE_BIN="$PWD/bin/exchange-dav"
export C
python3 -IB -m unittest discover -s tests -p 'test_*.py' -v

# Tests own their temporary Certificates, mountinfo, data, and Nextcloud instances.
echo "test-local complete; temporary fixtures cleaned by tests"
