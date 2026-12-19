#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
C=$PWD
export PATH="$C/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
central=false
if [[ ${1:-} == --central ]]; then
    central=true
    shift
    git archive HEAD services/lab-policy services/lab-runtime deploy/coder-pilot/workspace \
        deploy/platform/exchange_longhorn deploy/coder-candidate/r50/cloud \
        docs/coordination/workers/r50-exchange | tar x -C "$tmp"
else
    git archive 5383b9d2 services/lab-policy services/lab-runtime deploy/coder-pilot/workspace docs/coordination/workers/r50-exchange | tar x -C "$tmp"
    for item in w1-platform-storage:e808de4f w2-round6-auth-evidence:3ff4f1ab w3-round6-joint:5d437122 w4-round6-joint:1ff53761; do
        git -C "../worktrees/${item%:*}" diff --binary "${item#*:}" HEAD -- services/lab-policy services/lab-runtime deploy/coder-pilot/workspace deploy/platform/exchange_longhorn deploy/coder-candidate/r50/cloud | (cd "$tmp" && git apply --no-index -)
    done
fi
cd "$tmp"
rc=0
if [[ $# == 0 || $1 == Joint.* ]]; then
    python3 -IB "$C/scripts/review/r50/contract.py" "$@" || rc=1
fi
if [[ $# == 0 || $1 == Test* ]]; then
    export R50_DAV_JSON=$tmp/dav.json
    python3 -c 'import json,yaml,sys;print(json.dumps(yaml.safe_load(sys.stdin)))' < deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml >"$R50_DAV_JSON"
    cd services/lab-runtime
    fixture=combined-split
    if [[ $central == true ]] && ! grep -q ExchangeDAVPublisherNamespace internal/admission/handler.go; then
        fixture=combined  # pre-split central revision only
    fi
    cp "$C/scripts/review/r50/$fixture.go.txt" internal/admission/r50_combined_test.go
    go test ./internal/admission -run "${1:-TestR50Combined}" -count=1 -v || rc=1
fi
exit "$rc"
