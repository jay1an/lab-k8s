#!/bin/sh
# Render the pilot-scoped admission configuration.
#
# The base manifests match every namespace the runtime manages. A smallest
# pilot must NOT do that: the fail-closed webhook is scoped to the managed
# namespaces of the two pre-provisioned test identities, selected by
#   lab.example/managed-by=lab-runtime AND lab.example/owner-id In [uuid...]
#
# Two-stage operation is deliberate: the UUIDs do not exist until the test
# identities are created in the candidate IdP/Coder, so this script refuses to
# render anything before both UUIDs are supplied. There is no "match everything"
# fallback.
#
#   sh render-pilot.sh --owner-uuid <uuid> --owner-uuid <uuid> --out DIR
#
# It only writes files locally; it never applies anything.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=""
owners=""

while [ $# -gt 0 ]; do
  case "$1" in
    --owner-uuid) [ $# -ge 2 ] || { echo "--owner-uuid needs a value" >&2; exit 2; }; owners="$owners $2"; shift 2 ;;
    --out) [ $# -ge 2 ] || { echo "--out needs a directory" >&2; exit 2; }; out=$2; shift 2 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }

BASE="$here" WEBHOOK_OUT="$out" OWNERS="$owners" python3 - <<'PY'
import os
import re
import sys
import pathlib
import yaml

base = pathlib.Path(os.environ["BASE"])
out = pathlib.Path(os.environ["WEBHOOK_OUT"])
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]

uuid_re = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

if not owners:
    print("refusing to render: no owner UUIDs supplied", file=sys.stderr)
    print("the pilot must not attach a fail-closed webhook before the test identities exist", file=sys.stderr)
    sys.exit(1)
bad = [o for o in owners if not uuid_re.match(o)]
if bad:
    print("invalid owner UUID(s): " + ", ".join(bad), file=sys.stderr)
    sys.exit(1)
if len(set(owners)) != len(owners):
    print("duplicate owner UUID supplied", file=sys.stderr)
    sys.exit(1)

def scope_expression():
    # A fresh object each time: yaml.safe_dump would otherwise emit anchors.
    return {
        "key": "lab.example/owner-id",
        "operator": "In",
        "values": list(sorted(owners)),
    }

def scope(document):
    """Add the owner-id expression next to the managed-by label match."""
    selector = document["spec"]["matchConstraints"]["namespaceSelector"]
    labels = selector.setdefault("matchLabels", {})
    labels["lab.example/managed-by"] = "lab-runtime"
    expressions = selector.setdefault("matchExpressions", [])
    expressions[:] = [e for e in expressions if e.get("key") != "lab.example/owner-id"]
    expressions.append(scope_expression())
    return document

out.mkdir(parents=True, exist_ok=True)

webhook = yaml.safe_load((base / "webhook.yaml").read_text())
for hook in webhook["webhooks"]:
    selector = hook.setdefault("namespaceSelector", {})
    selector.setdefault("matchLabels", {})["lab.example/managed-by"] = "lab-runtime"
    expressions = selector.setdefault("matchExpressions", [])
    expressions[:] = [e for e in expressions if e.get("key") != "lab.example/owner-id"]
    expressions.append(scope_expression())
with open(out / "webhook.yaml", "w") as handle:
    yaml.safe_dump(webhook, handle, sort_keys=False)

policies = [d for d in yaml.safe_load_all((base / "policies/static-rules.yaml").read_text()) if d]
scoped = []
for document in policies:
    if document["kind"] == "ValidatingAdmissionPolicy":
        scope(document)
    scoped.append(document)
with open(out / "static-rules.yaml", "w") as handle:
    yaml.safe_dump_all(scoped, handle, sort_keys=False)

with open(out / "SCOPE.txt", "w") as handle:
    handle.write(
        "Pilot admission scope\n"
        "  lab.example/managed-by=lab-runtime\n"
        "  lab.example/owner-id In [%s]\n"
        "Everything else (system, infrastructure, legacy Coder, other users) is outside the webhook.\n"
        % ", ".join(sorted(owners))
    )

print(f"rendered pilot scope for {len(owners)} owner(s) into {out}")
PY
