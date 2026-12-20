#!/bin/bash
# One host only. Stops after collecting verified pilot evidence, before a ready transition.
set -euo pipefail
cd /home/jay1an/coder/development
[[ $(hostname -s) == lab-control-01 && $(id -u) != 0 ]]
[[ $(kubectl config current-context) == kubernetes-admin@lab-gpu-cloud ]]
case ${1:-} in --check|--apply) ;; *) echo 'Use --check or --apply';exit 2;; esac
python3 -IB scripts/review/r50/minimum14.py
python3 -IBu scripts/operations/exchange_pilot.py
python3 -IBu - <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path('scripts/operations').resolve()))
from exchange_volume import phase,volume,b,ns,claim,path,require
uid,handle=volume()
require(phase()=='pending','pilot must be pending')
anchor=json.loads((path.parent/'volume.json').read_text())
require(anchor==dict(binding=b,namespace=ns,claim=claim,pvc_uid=uid,volume_handle=handle),'anchor mismatch')
print('PASS existing pending pilot and retained volume')
PY
python3 -IBu scripts/operations/exchange_release.py --runtime-only
if [[ $1 == --check ]]; then
  bash scripts/operations/exchange_control_stage.sh --check-runtime
  exit 0
fi
bash scripts/operations/exchange_control_stage.sh --stage-runtime
python3 -IBu scripts/operations/exchange_release.py --runtime-only --apply
python3 -IBu scripts/operations/exchange_init.py --check-minimum
python3 -IBu scripts/operations/exchange_init.py
echo 'PASS pilot volume initialized and verified. No new user access granted.'
