#!/bin/sh
# Check-only by default; --execute is an operator terminal action after the
# label plan is reviewed. It labels only the two named verified compute nodes.
set -eu
if [ "${1:-}" != "--execute" ]; then
  printf '%s\n' 'Review cluster/gpu-pool-labels.yaml, then run this with --execute from the operator terminal (kubectl credentials required).'
  exit 0
fi
for node in lab-t4-01 lab-t4-02; do
  kubectl label node "$node" lab.example/role=compute lab.example/pool=gpu-standard lab.example/gpu-model=Tesla-T4 --overwrite
done
kubectl apply -f "$(dirname "$0")/nvidia-workspace-runtimeclass.yaml"
