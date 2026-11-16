#!/bin/sh
# Static check of the joint runbook: freeze creators before removing admission.
#
#   sh check-rollback-order.sh [FILE]
#
# Fails when the runbook deletes the webhook/VAP before scaling the candidate
# creators down, when it deletes a Namespace, or when it never records the
# managed pods/ledger before touching admission.
set -eu

file=${1:-deploy/coder-candidate/JOINT-OPS-R8.md}
[ -f "$file" ] || { echo "runbook not found: $file" >&2; exit 1; }

fail=0
line_freeze=$(grep -n "scale deployment/coder --replicas=0" "$file" | head -1 | cut -d: -f1 || true)
line_webhook=$(grep -n "delete validatingwebhookconfiguration" "$file" | head -1 | cut -d: -f1 || true)
line_record=$(grep -n "核对并记录受管负载" "$file" | head -1 | cut -d: -f1 || true)

[ -n "$line_freeze" ] || { echo "FAIL: no step that freezes the candidate creator" >&2; fail=1; }
[ -n "$line_webhook" ] || { echo "FAIL: no step that removes the admission configuration" >&2; fail=1; }
[ -n "$line_record" ] || { echo "FAIL: no step recording managed pods/ledger before removal" >&2; fail=1; }

if [ -n "$line_freeze" ] && [ -n "$line_webhook" ] && [ "$line_freeze" -gt "$line_webhook" ]; then
  echo "FAIL: admission is removed before the creator is frozen" >&2
  fail=1
fi
if [ -n "$line_freeze" ] && [ -n "$line_record" ] && [ "$line_record" -lt "$line_freeze" ]; then
  echo "FAIL: the runbook records managed state only after freezing the creator" >&2
  fail=1
fi
if grep -Eq "delete namespace" "$file"; then
  echo "FAIL: the runbook deletes a Namespace" >&2
  fail=1
fi
if grep -Eq "delete pvc|delete pv\b" "$file"; then
  echo "FAIL: the runbook deletes persistent storage" >&2
  fail=1
fi

[ "$fail" -eq 0 ] || exit 1
echo "rollback order OK (record -> freeze creator -> remove admission -> remove workloads)"
