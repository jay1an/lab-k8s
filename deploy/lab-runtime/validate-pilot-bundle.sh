#!/bin/sh
# Validate the exact file an operator is about to apply.
#
#   sh validate-pilot-bundle.sh --bundle FILE --stage admission|full \
#      --owner-uuid U1 --owner-uuid U2
#   sh validate-pilot-bundle.sh --bundle FILE --stage base
#
# admission/full: exactly one ValidatingWebhookConfiguration with three entries,
#   two ValidatingAdmissionPolicies and two bindings; every selector scopes to
#   managed-by=lab-runtime AND owner-id In [the same two UUID v4 values]; every
#   failurePolicy is Fail; every binding is Deny and names a real policy.
# base: no admission object at all (so it can be applied before identities).
set -eu

bundle=""
stage=""
owners=""
while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) bundle=$2; shift 2 ;;
    --stage) stage=$2; shift 2 ;;
    --owner-uuid) owners="$owners $2"; shift 2 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$bundle" ] && [ -f "$bundle" ] || { echo "provide --bundle FILE" >&2; exit 2; }
case "$stage" in admission|full|base) : ;; *) echo "--stage must be base, admission or full" >&2; exit 2 ;; esac

BUNDLE="$bundle" STAGE="$stage" OWNERS="$owners" python3 - <<'PY'
import os, re, sys, yaml

bundle = os.environ["BUNDLE"]
stage = os.environ["STAGE"]
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]
UUID_V4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

document = [d for d in yaml.safe_load_all(open(bundle)) if d]
problems = []
ADMISSION = {"ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}

if stage == "base":
    present = [d["kind"] for d in document if d["kind"] in ADMISSION]
    if present:
        problems.append(f"base stage must not contain admission objects: {present}")
else:
    if len(owners) != 2 or len(set(owners)) != 2 or any(
            not UUID_V4.match(o) or o == "00000000-0000-0000-0000-000000000000" for o in owners):
        print("exactly two distinct canonical UUID v4 owners are required", file=sys.stderr)
        sys.exit(2)
    configurations = [d for d in document if d["kind"] == "ValidatingWebhookConfiguration"]
    hooks = [h for c in configurations for h in c.get("webhooks", [])]
    policies = [d for d in document if d["kind"] == "ValidatingAdmissionPolicy"]
    bindings = [d for d in document if d["kind"] == "ValidatingAdmissionPolicyBinding"]
    if len(configurations) != 1:
        problems.append(f"expected 1 webhook configuration, found {len(configurations)}")
    if len(hooks) != 3:
        problems.append(f"expected 3 webhook entries, found {len(hooks)}")
    if len(policies) != 2:
        problems.append(f"expected 2 policies, found {len(policies)}")
    if len(bindings) != 2:
        problems.append(f"expected 2 bindings, found {len(bindings)}")
    if sorted(h["name"] for h in hooks) != sorted([
            "workspaces.lab-runtime.lab.example",
            "binding.lab-runtime.lab.example",
            "ephemeral.lab-runtime.lab.example"]):
        problems.append("webhook names do not match the frozen set")
    if sorted(p["metadata"]["name"] for p in policies) != ["lab-runtime-static-pod", "lab-runtime-static-workload"]:
        problems.append("policy names do not match the frozen set")
    names = {p["metadata"]["name"] for p in policies}
    for binding in bindings:
        if binding["spec"].get("policyName") not in names:
            problems.append(f"{binding['metadata']['name']}: dangling policyName")
        if binding["spec"].get("validationActions") != ["Deny"]:
            problems.append(f"{binding['metadata']['name']}: validationActions must be Deny")

    def check_selector(selector, name):
        selector = selector or {}
        if (selector.get("matchLabels") or {}).get("lab.example/managed-by") != "lab-runtime":
            problems.append(f"{name}: managed-by scope missing")
        expressions = selector.get("matchExpressions") or []
        if len(expressions) != 1:
            problems.append(f"{name}: expected exactly one matchExpression")
            return
        expression = expressions[0]
        if expression.get("key") != "lab.example/owner-id":
            problems.append(f"{name}: unexpected expression key")
        if expression.get("operator") != "In":
            problems.append(f"{name}: operator must be In")
        if sorted(expression.get("values") or []) != sorted(owners):
            problems.append(f"{name}: owner set does not match the two verified UUIDs")

    for hook in hooks:
        if hook.get("failurePolicy") != "Fail":
            problems.append(f"{hook['name']}: failurePolicy must be Fail")
        check_selector(hook.get("namespaceSelector"), hook["name"])
        rules = hook.get("rules") or []
        if not rules:
            problems.append(f"{hook['name']}: no rules")
    for policy in policies:
        if policy["spec"].get("failurePolicy") != "Fail":
            problems.append(f"{policy['metadata']['name']}: failurePolicy must be Fail")
        check_selector(policy["spec"].get("matchConstraints", {}).get("namespaceSelector"),
                       policy["metadata"]["name"])
        if not policy["spec"].get("validations"):
            problems.append(f"{policy['metadata']['name']}: no validations")

if problems:
    for problem in problems:
        print("FAIL: " + problem, file=sys.stderr)
    sys.exit(1)
print(f"bundle OK ({stage}, {len(document)} objects)")
PY
