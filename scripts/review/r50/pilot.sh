#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
C=$PWD
export PATH="$C/../tools/go/bin:$PATH" GOPROXY=off GOTOOLCHAIN=local
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export R50_PILOT=$tmp
if [[ ${1:-} == --central ]]; then
  git archive HEAD services/lab-runtime deploy/platform/exchange_longhorn deploy/coder-candidate/r50/cloud | tar -xC "$tmp"
else
  git -C ../worktrees/w1-platform-storage archive HEAD deploy/platform/exchange_longhorn | tar -xC "$tmp"
  git -C ../worktrees/w3-round6-joint archive HEAD services/lab-runtime | tar -xC "$tmp"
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
cd services/lab-runtime
cp "$C/scripts/review/r50/pilot.go.txt" internal/admission/r50_pilot_test.go
go test ./internal/admission -run '^TestR50Pilot$' -count=1 -v
