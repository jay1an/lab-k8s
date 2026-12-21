#!/bin/bash
# R50/18: only the 01 runtime. The original initialized exchange volume stays in place.
set -euo pipefail
cd /home/jay1an/coder/development
[[ $(hostname -s) == lab-control-01 && $(id -u) != 0 ]]
[[ $(kubectl config current-context) == kubernetes-admin@lab-gpu-cloud ]]
case ${1:-} in --check|--trial) ;; *) echo 'Use --check or --trial'; exit 2;; esac
ops=scripts/operations
python3 -IBu "$ops/exchange_workspace.py" --check
python3 -IBu "$ops/exchange_release.py" --runtime-only
if [[ $1 == --check ]]; then
    bash "$ops/exchange_control_stage.sh" --check-runtime
    exit 0
fi
bash "$ops/exchange_control_stage.sh" --stage-runtime
python3 -IBu "$ops/exchange_release.py" --runtime-only --apply
kubectl -n lab-runtime-system rollout status deployment/lab-runtime --timeout=150s
python3 -IBu "$ops/exchange_workspace.py" --trial
echo 'PASS R50 pilot round trip, temporary Cloud mount retired and workspace capacity released'
