#!/bin/sh
# Structural check: the main template must gate every managed workload.
#
# Terraform cannot be planned here (the coder provider needs a live server), so
# this verifies the wiring that makes the gate effective:
#   * the gate data source and resource exist,
#   * the gate is only enabled for start/create/update/restart,
#   * every managed Kubernetes resource depends on the gate,
#   * the protected instance labels and the allow precondition are present.
#
# Exit code is non-zero when any of these is missing.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
tf="$here/main.tf"
fail=0

need() {
  if ! grep -q "$1" "$tf"; then
    echo "missing: $2" >&2
    fail=1
  fi
}

need 'data "external" "lab_policy_admit"' "gate data source"
need 'resource "terraform_data" "lab_policy_gate"' "gate resource"
need 'gate_transitions = \["start", "create", "update", "restart"\]' "gate transitions"
need 'result.allow == "true"' "allow precondition"
need 'for key in \["namespace", "home_claim", "home_volume", "uid", "gid", "build_id", "reservation_id", "spec_revision"\]' "trusted identity precondition"
need 'lab.example/build-id' "build-id label"
need 'lab.example/reservation-id' "reservation-id label"
need 'lab.example/spec-revision' "spec-revision label"
need 'lab.example/managed-by' "managed-by label"

# Every managed Kubernetes workload must depend on the gate.
for resource in kubernetes_service_v1 kubernetes_deployment_v1; do
  block=$(awk -v r="resource \"$resource\"" 'index($0, r) {p=1} p {print} p && /^}/ {exit}' "$tf")
  if ! printf '%s' "$block" | grep -q 'depends_on = \[terraform_data.lab_policy_gate\]'; then
    echo "missing gate dependency on $resource" >&2
    fail=1
  fi
done

if [ "$fail" -ne 0 ]; then
  echo "gate wiring check failed" >&2
  exit 1
fi
echo "gate wiring check passed"
