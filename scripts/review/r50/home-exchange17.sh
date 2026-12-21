#!/bin/bash
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "${1:-$here/../../../services/lab-runtime}"
overlay=$(mktemp)
trap 'rm -f "$overlay"' EXIT
printf '{"Replace":{"%s/internal/admission/central17_test.go":"%s/home-exchange17.go.txt"}}\n' "$(pwd -P)" "$here" > "$overlay"
go test -overlay="$overlay" ./internal/admission -run '^TestCentralHomeExchange17$' -count=1 -v
