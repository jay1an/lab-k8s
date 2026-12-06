#!/bin/sh
# Check-only by default. --execute is an operator terminal action after review.
# Verify role and GPU model first; only then write the pool label. A conflict
# stops without changing the node. RuntimeClass application is a separate step.
set -eu
KUBECTL="${KUBECTL:-kubectl}"
if [ "${1:-}" != "--execute" ]; then
  printf '%s\n' 'Review cluster/gpu-pool-labels.yaml, then run this with --execute from the operator terminal.'
  exit 0
fi
for node in lab-t4-01 lab-t4-02; do
  row=$("$KUBECTL" get node "$node" \
    -o custom-columns='ROLE:.metadata.labels.lab\.example/role,GPU:.metadata.labels.lab\.example/gpu-model,POOL:.metadata.labels.lab\.example/pool' \
    --no-headers 2>/dev/null) || { echo "cannot read node $node; stop" >&2; exit 2; }
  set -- $row
  role=${1:-}; gpu=${2:-}; pool=${3:-}
  # kubectl custom-columns renders an absent label as <none>.
  if [ "$pool" = "<none>" ]; then pool=""; fi
  if [ "$role" != "compute" ] || [ "$gpu" != "Tesla-T4" ]; then
    echo "node $node role/gpu mismatch (role=$role gpu=$gpu); stop" >&2; exit 2
  fi
  if [ -n "$pool" ] && [ "$pool" != "gpu-standard" ]; then
    echo "node $node already has conflicting pool=$pool; stop" >&2; exit 2
  fi
  if [ "$pool" = "gpu-standard" ]; then
    echo "node $node already has pool=gpu-standard; no write"
  else
    "$KUBECTL" label node "$node" lab.example/pool=gpu-standard --overwrite
  fi
done
