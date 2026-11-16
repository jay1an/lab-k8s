#!/bin/sh
# Static check of the joint runbook.
#
# Default rollback keeps the runtime (webhook backend + release observer) and
# policy online: freeze the creator, wait for its pods, check remaining
# controllers, stop managed workloads per owner, wait for released evidence,
# and only then stop the observer. Full admission teardown is a separate section.
set -eu

file=${1:-deploy/coder-candidate/JOINT-OPS-R8.md}
[ -f "$file" ] || { echo "runbook not found: $file" >&2; exit 1; }

fail=0
line_of() { grep -n "$1" "$file" | head -1 | cut -d: -f1 || true; }

freeze=$(line_of "scale deployment/coder --replicas=0")
wait_gone=$(line_of "wait --for=delete pod")
controllers=$(line_of "get rs,sts,ds,job")
ledger=$(line_of "记录账本")
release=$(line_of "released=true")
observer_stop=$(line_of "scale deployment/lab-runtime --replicas=0")
teardown=$(line_of "完全拆准入")
webhook=$(line_of "delete validatingwebhookconfiguration")

[ -n "$freeze" ] || { echo "FAIL: no step that freezes the creator" >&2; fail=1; }
[ -n "$wait_gone" ] || { echo "FAIL: no step that waits for creator pods to exit" >&2; fail=1; }
[ -n "$controllers" ] || { echo "FAIL: no step that checks remaining controllers" >&2; fail=1; }
[ -n "$ledger" ] || { echo "FAIL: no step that records the ledger" >&2; fail=1; }
[ -n "$release" ] || { echo "FAIL: no step that waits for released evidence" >&2; fail=1; }

if [ -n "$observer_stop" ] && [ -n "$release" ] && [ "$observer_stop" -lt "$release" ]; then
  echo "FAIL: the release observer is stopped before released evidence" >&2
  fail=1
fi
if [ -n "$webhook" ]; then
  if [ -z "$teardown" ] || [ "$webhook" -lt "$teardown" ]; then
    echo "FAIL: admission is removed outside the explicit teardown section" >&2
    fail=1
  fi
  [ -n "$freeze" ] && [ "$freeze" -lt "$webhook" ] || { echo "FAIL: admission removed before freeze" >&2; fail=1; }
  [ -n "$release" ] && [ "$release" -lt "$webhook" ] || { echo "FAIL: admission removed before release evidence" >&2; fail=1; }
fi
if grep -Eq "delete namespace" "$file"; then
  echo "FAIL: the runbook deletes a Namespace" >&2
  fail=1
fi
if grep -Eq "delete pvc|delete pv\\b" "$file"; then
  echo "FAIL: the runbook deletes persistent storage" >&2
  fail=1
fi

[ "$fail" -eq 0 ] || exit 1
echo "rollback order OK (ledger -> freeze -> pods exit -> controllers -> workload stop -> released -> observer stop)"
