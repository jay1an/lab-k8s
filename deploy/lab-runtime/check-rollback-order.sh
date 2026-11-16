#!/bin/sh
# Static check of the joint runbook.
#
#   sh check-rollback-order.sh [FILE]
#
# Default rollback must keep admission protection: freeze the candidate creators,
# wait for their pods to disappear, check for remaining controllers, and only
# then stop services. Deleting the webhook/VAP is allowed only inside the
# separate "完全拆准入" precondition section, after the freeze/wait/check steps.
# Namespace and persistent-storage deletion are never allowed.
set -eu

file=${1:-deploy/coder-candidate/JOINT-OPS-R8.md}
[ -f "$file" ] || { echo "runbook not found: $file" >&2; exit 1; }

fail=0
line_of() { grep -n "$1" "$file" | head -1 | cut -d: -f1 || true; }

freeze=$(line_of "scale deployment/coder --replicas=0")
wait_gone=$(line_of "wait --for=delete pod")
controllers=$(line_of "get rs,sts,ds,job")
ledger=$(line_of "账本")
teardown=$(line_of "完全拆准入")
webhook=$(line_of "delete validatingwebhookconfiguration")

[ -n "$freeze" ] || { echo "FAIL: no step that freezes the candidate creator" >&2; fail=1; }
[ -n "$wait_gone" ] || { echo "FAIL: no step that waits for creator pods to disappear" >&2; fail=1; }
[ -n "$controllers" ] || { echo "FAIL: no step that checks remaining workload controllers" >&2; fail=1; }
[ -n "$ledger" ] || { echo "FAIL: no step that records the ledger state" >&2; fail=1; }

if [ -n "$freeze" ] && [ -n "$wait_gone" ] && [ "$wait_gone" -lt "$freeze" ]; then
  echo "FAIL: waiting for pods happens before the creator is frozen" >&2
  fail=1
fi
if [ -n "$freeze" ] && [ -n "$controllers" ] && [ "$controllers" -lt "$freeze" ]; then
  echo "FAIL: controller check happens before the creator is frozen" >&2
  fail=1
fi

if [ -n "$webhook" ]; then
  if [ -z "$teardown" ] || [ "$webhook" -lt "$teardown" ]; then
    echo "FAIL: admission is removed outside the explicit teardown section" >&2
    fail=1
  fi
  [ -n "$freeze" ] && [ "$freeze" -lt "$webhook" ] || { echo "FAIL: admission removed before freeze" >&2; fail=1; }
  [ -n "$wait_gone" ] && [ "$wait_gone" -lt "$webhook" ] || { echo "FAIL: admission removed before pods exit" >&2; fail=1; }
  [ -n "$controllers" ] && [ "$controllers" -lt "$webhook" ] || { echo "FAIL: admission removed before controller check" >&2; fail=1; }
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
echo "rollback order OK (record ledger -> freeze -> wait pods gone -> check controllers -> stop services)"
