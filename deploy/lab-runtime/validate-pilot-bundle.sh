#!/bin/sh
# Validate the exact file an operator is about to apply.
#
#   sh validate-pilot-bundle.sh --bundle FILE --stage admission|full \
#      --owner-uuid U1 --owner-uuid U2
#   sh validate-pilot-bundle.sh --bundle FILE --stage base
#
# admission/full: one ValidatingWebhookConfiguration with three entries whose
#   apiGroups/apiVersions/operations/resources/scope and service endpoint are
#   frozen, two ValidatingAdmissionPolicies with one binding each (one-to-one),
#   managed-by plus owner-id In [the same two UUID v4], and failurePolicy Fail.
# base: no admission object at all.
#
# The rules live in pilot_bundle_lib.py, which the renderer imports as well, so
# the self-check and this external validator are the same code.
set -eu

bundle=""
stage=""
owners=""
while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) bundle=$2; shift 2 ;;
    --stage) stage=$2; shift 2 ;;
    --owner-uuid) owners="$owners $2"; shift 2 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$bundle" ] && [ -f "$bundle" ] || { echo "provide --bundle FILE" >&2; exit 2; }
case "$stage" in admission|full|base) : ;; *) echo "--stage must be base, admission or full" >&2; exit 2 ;; esac

BUNDLE="$bundle" STAGE="$stage" OWNERS="$owners" \
  BASE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) \
  python3 - <<'PY'
import os
import sys

import yaml

sys.path.insert(0, os.environ["BASE_DIR"])
import pilot_bundle_lib  # noqa: E402

document = [d for d in yaml.safe_load_all(open(os.environ["BUNDLE"])) if d]
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]
problems = pilot_bundle_lib.validate(document, os.environ["STAGE"], owners)
if problems:
    for problem in problems:
        print("FAIL: " + problem, file=sys.stderr)
    sys.exit(1)
print("bundle OK (%s, %d objects)" % (os.environ["STAGE"], len(document)))
PY
