#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
C=$PWD
export PATH="$C/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export R50_PILOT=$tmp
central=false
if [[ ${1:-} == --central ]]; then
    central=true
  shift
  git archive HEAD services/lab-runtime deploy/lab-runtime/r50-exchange-pilot deploy/platform/exchange_longhorn deploy/coder-candidate/r50/cloud | tar -xC "$tmp"
else
  git -C ../worktrees/w1-platform-storage archive HEAD deploy/platform/exchange_longhorn | tar -xC "$tmp"
  git -C ../worktrees/w3-round6-joint archive HEAD services/lab-runtime deploy/lab-runtime/r50-exchange-pilot | tar -xC "$tmp"
  git -C ../worktrees/w4-round6-joint archive HEAD deploy/coder-candidate/r50/cloud | tar -xC "$tmp"
fi
cd "$tmp"
python3 -IB - <<'PY'
from pathlib import Path
import sys,json,yaml
sys.path.insert(0,'deploy/platform')
from exchange_longhorn import contract
p=Path('deploy/platform/exchange_longhorn/tests')
row=json.loads((p/'fixtures.json').read_text())[0]
for obj in (contract.pending_pvc(row,True),json.loads((p/'bootstrap-pod.example.json').read_text())['pod'],
            yaml.safe_load(Path('deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml').read_text())):
    Path(obj['kind']+'.json').write_text(json.dumps(obj))
PY
if [[ ${1:-} == --server-dry-run ]]; then
  manifests=deploy/lab-runtime/r50-exchange-pilot
  # The named webhook may already be installed. Validate a fresh name
  # without replacing the live certificate or touching any live rules.
  sed "s/^  name: lab-runtime-exchange-pilot$/  name: lab-runtime-exchange-dry-$$/" "$manifests/webhook.yaml" |
    kubectl create --dry-run=server -f -
  sed 's/namespace: coder-u-00000000-0000-4000-8000-000000000001/namespace: lab-longhorn-nas-test/' "$manifests/rbac.yaml" |
    kubectl -n lab-longhorn-nas-test create --dry-run=server -f -
  kubectl -n lab-cloud create --dry-run=server -f deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/networkpolicy-cloud.yaml
  python3 -IB - <<'CHECK'
import json, subprocess
from pathlib import Path
for kind in ('Pod','Deployment'):
    path=Path(kind+'.json')
    obj=json.loads(path.read_text())
    ns=obj['metadata']['namespace']
    obj['metadata']['namespace']='lab-longhorn-nas-test'
    defaulted=json.loads(subprocess.check_output(
        ['kubectl','-n','lab-longhorn-nas-test','create','--dry-run=server','-f','-','-o','json'],
        text=True,input=json.dumps(obj),timeout=60))
    defaulted['metadata']['namespace']=ns
    path.write_text(json.dumps(defaulted))
CHECK
fi
cd services/lab-runtime
fixture=pilot-split
if [[ $central == true ]] && ! grep -q ExchangeDAVPublisherNamespace internal/admission/handler.go; then
    fixture=pilot  # pre-split central revision only
fi
cp "$C/scripts/review/r50/$fixture.go.txt" internal/admission/r50_pilot_test.go
if [[ ${1:-} == --lifecycle ]]; then
  cp "$C/scripts/review/r50/lifecycle.go.txt" internal/admission/r50_lifecycle_test.go
  exec go test ./internal/admission -run "^TestR50PilotClaimLifecycle$" -count=1 -v
fi
go test ./internal/admission -run '^TestR50Pilot(Workspace)?$' -count=1 -v
