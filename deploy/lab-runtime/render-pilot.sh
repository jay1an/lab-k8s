#!/bin/sh
# Render the pilot admission bundle: exactly two verified test identities.
#
# The base kustomization still contains unscoped admission objects. Applying
# that base and then overwriting it would leave a window with a global,
# fail-closed webhook. This renderer therefore emits the complete pilot
# deployment in one of two shapes, and never a half-scoped file:
#
#   --stage base        runtime only, WITHOUT any admission object
#                       (usable before the test identities exist)
#   --stage admission    only the scoped webhook + 2 VAPs + 2 bindings
#   --stage full        base + admission in one bundle
#
# Admission rendering requires exactly two distinct canonical UUID v4 owner
# ids; anything else is refused. There is no "match everything" fallback.
#
#   sh render-pilot.sh --stage base --out DIR
#   sh render-pilot.sh --stage admission --owner-uuid U1 --owner-uuid U2 --out DIR
#
# It only writes local files and never applies anything.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=""
stage=""
owners=""

while [ $# -gt 0 ]; do
  case "$1" in
    --owner-uuid) [ $# -ge 2 ] || { echo "--owner-uuid needs a value" >&2; exit 2; }; owners="$owners $2"; shift 2 ;;
    --out) [ $# -ge 2 ] || { echo "--out needs a directory" >&2; exit 2; }; out=$2; shift 2 ;;
    --stage) [ $# -ge 2 ] || { echo "--stage needs base|admission|full" >&2; exit 2; }; stage=$2; shift 2 ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
case "$stage" in base|admission|full) : ;; *) echo "--stage must be base, admission or full" >&2; exit 2 ;; esac
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }

BASE="$here" OUT="$out" STAGE="$stage" OWNERS="$owners" python3 - <<'PY'
import os
import re
import subprocess
import sys
import pathlib
import yaml

base = pathlib.Path(os.environ["BASE"])
out = pathlib.Path(os.environ["OUT"])
stage = os.environ["STAGE"]
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]

# Canonical UUID v4 only: version nibble 4, variant 8/9/a/b, not all zeros.
UUID_V4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)

def validate_owners():
    if len(owners) != 2:
        print(f"refusing to render: exactly two owner UUIDs are required, got {len(owners)}", file=sys.stderr)
        return False
    if len(set(owners)) != 2:
        print("refusing to render: the two owner UUIDs must differ", file=sys.stderr)
        return False
    for owner in owners:
        if not UUID_V4.match(owner) or owner == "00000000-0000-0000-0000-000000000000":
            print(f"refusing to render: {owner!r} is not a canonical UUID v4", file=sys.stderr)
            return False
    return True

if stage in ("admission", "full") and not validate_owners():
    sys.exit(1)

ADMISSION_KINDS = {"ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}

def load_base():
    rendered = subprocess.run(
        ["kubectl", "kustomize", str(base)],
        capture_output=True, text=True, check=True,
    )
    return [d for d in yaml.safe_load_all(rendered.stdout) if d]

def scoped_selector(selector):
    selector = selector or {}
    labels = dict(selector.get("matchLabels") or {})
    labels["lab.example/managed-by"] = "lab-runtime"
    selector["matchLabels"] = labels
    selector["matchExpressions"] = [{
        "key": "lab.example/owner-id",
        "operator": "In",
        "values": list(sorted(owners)),
    }]
    return selector

def scoped_admission():
    webhook = yaml.safe_load((base / "webhook.yaml").read_text())
    objects = []
    for hook in webhook["webhooks"]:
        hook["namespaceSelector"] = scoped_selector(hook.get("namespaceSelector"))
    objects.append(webhook)
    for document in [d for d in yaml.safe_load_all((base / "policies/static-rules.yaml").read_text()) if d]:
        if document["kind"] == "ValidatingAdmissionPolicy":
            document["spec"]["matchConstraints"]["namespaceSelector"] = scoped_selector(
                document["spec"]["matchConstraints"].get("namespaceSelector"))
        objects.append(document)
    return objects

def check_selector(selector, owners, name):
    problems = []
    selector = selector or {}
    labels = selector.get("matchLabels") or {}
    if labels.get("lab.example/managed-by") != "lab-runtime":
        problems.append(f"{name}: managed-by scope missing")
    expressions = selector.get("matchExpressions") or []
    if len(expressions) != 1:
        problems.append(f"{name}: expected exactly one matchExpression")
        return problems
    expression = expressions[0]
    if expression.get("key") != "lab.example/owner-id":
        problems.append(f"{name}: unexpected expression key {expression.get('key')!r}")
    if expression.get("operator") != "In":
        problems.append(f"{name}: operator must be In, not {expression.get('operator')!r}")
    if sorted(expression.get("values") or []) != sorted(owners):
        problems.append(f"{name}: owner set does not match the two verified UUIDs")
    return problems


base_objects = [d for d in load_base() if d["kind"] not in ADMISSION_KINDS]
admission_objects = scoped_admission() if stage in ("admission", "full") else []

objects = base_objects if stage == "base" else admission_objects
if stage == "full":
    objects = base_objects + admission_objects

out.mkdir(parents=True, exist_ok=True)
target = out / ("pilot-bundle.yaml" if stage == "full" else f"pilot-{stage}.yaml")
with open(target, "w") as handle:
    yaml.safe_dump_all(objects, handle, sort_keys=False)

# Validate the file that was just written: the apply target itself, not a copy.
if stage in ("admission", "full"):
    document = [d for d in yaml.safe_load_all(target.read_text()) if d]
    configurations = [d for d in document if d["kind"] == "ValidatingWebhookConfiguration"]
    hooks = [h for c in configurations for h in c.get("webhooks", [])]
    policies = [d for d in document if d["kind"] == "ValidatingAdmissionPolicy"]
    bindings = [d for d in document if d["kind"] == "ValidatingAdmissionPolicyBinding"]
    problems = []
    if len(configurations) != 1:
        problems.append(f"expected 1 ValidatingWebhookConfiguration object, found {len(configurations)}")
    if len(hooks) != 3:
        problems.append(f"expected 3 webhook entries, found {len(hooks)}")
    if len(policies) != 2:
        problems.append(f"expected 2 policies, found {len(policies)}")
    if len(bindings) != 2:
        problems.append(f"expected 2 bindings, found {len(bindings)}")
    for hook in hooks:
        if hook.get("failurePolicy") != "Fail":
            problems.append(f"{hook['name']}: failurePolicy")
        problems.extend(check_selector(hook.get("namespaceSelector"), owners, hook["name"]))
    for policy in policies:
        if policy["spec"].get("failurePolicy") != "Fail":
            problems.append(f"{policy['metadata']['name']}: failurePolicy")
        problems.extend(check_selector(
            policy["spec"].get("matchConstraints", {}).get("namespaceSelector"),
            owners, policy["metadata"]["name"]))
    for binding in bindings:
        if binding["spec"].get("policyName") not in {p["metadata"]["name"] for p in policies}:
            problems.append(f"{binding['metadata']['name']}: dangling policyName")
        if binding["spec"].get("validationActions") != ["Deny"]:
            problems.append(f"{binding['metadata']['name']}: validationActions must be Deny")
    if problems:
        target.unlink(missing_ok=True)
        for problem in problems:
            print("bundle invalid: " + problem, file=sys.stderr)
        sys.exit(1)

print(f"wrote {target} ({len(objects)} objects, stage={stage})")
PY
