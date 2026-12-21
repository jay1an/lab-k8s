#!/bin/bash
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "${1:-$here/../../../services/lab-runtime}"
overlay=$(mktemp)
trap 'rm -f "$overlay"' EXIT
printf '{"Replace":{"%s/internal/controller/central18_test.go":"%s/dav18.go.txt"}}\n' "$(pwd -P)" "$here" > "$overlay"
go test -overlay="$overlay" ./internal/controller -run '^TestCentral.*DAV18$' -count=1 -v
