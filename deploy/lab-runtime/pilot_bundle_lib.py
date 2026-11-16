"""Shared validation for the pilot admission bundle.

Both the renderer's self-check and the standalone validator import this module,
so the file an operator applies is checked by exactly the same rules that
produced it.
"""
import re

UUID_V4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

# Frozen semantics: a webhook that loses one of these resources no longer covers
# the workload it exists for, so the bundle must be rejected.
EXPECTED_WEBHOOKS = {
    "workspaces.lab-runtime.lab.example": [
        {"apiGroups": [""], "apiVersions": ["v1"], "operations": ["CREATE", "UPDATE"],
         "resources": ["pods"], "scope": "Namespaced"},
        {"apiGroups": ["apps"], "apiVersions": ["v1"], "operations": ["CREATE", "UPDATE"],
         "resources": ["deployments", "replicasets", "statefulsets", "daemonsets"], "scope": "Namespaced"},
        {"apiGroups": ["batch"], "apiVersions": ["v1"], "operations": ["CREATE", "UPDATE"],
         "resources": ["jobs"], "scope": "Namespaced"},
    ],
    "binding.lab-runtime.lab.example": [
        {"apiGroups": [""], "apiVersions": ["v1"], "operations": ["CREATE"],
         "resources": ["pods/binding"], "scope": "Namespaced"},
        {"apiGroups": ["apps"], "apiVersions": ["v1"], "operations": ["UPDATE"],
         "resources": ["deployments/scale", "statefulsets/scale", "replicasets/scale"], "scope": "Namespaced"},
    ],
    "ephemeral.lab-runtime.lab.example": [
        {"apiGroups": [""], "apiVersions": ["v1"], "operations": ["CREATE", "UPDATE"],
         "resources": ["pods/ephemeralcontainers"], "scope": "Namespaced"},
    ],
}

EXPECTED_POLICY_BINDINGS = {
    "lab-runtime-static-pod": "lab-runtime-static-pod",
    "lab-runtime-static-workload": "lab-runtime-static-workload",
}

SERVICE = {"name": "lab-runtime", "namespace": "lab-runtime-system", "path": "/validate", "port": 443}
ADMISSION_KINDS = {"ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}


def valid_owner(value):
    return bool(UUID_V4.match(value)) and value != "00000000-0000-0000-0000-000000000000"


def validate(document, stage, owners):
    problems = []
    owners = [o.strip() for o in owners if o.strip()]

    if stage == "base":
        present = [d.get("kind") for d in document if d.get("kind") in ADMISSION_KINDS]
        if present:
            problems.append(f"base stage must not contain admission objects: {present}")
        return problems

    if len(owners) != 2 or len(set(owners)) != 2 or not all(valid_owner(o) for o in owners):
        problems.append("exactly two distinct canonical UUID v4 owners are required")
        return problems

    configurations = [d for d in document if d["kind"] == "ValidatingWebhookConfiguration"]
    hooks = [h for c in configurations for h in c.get("webhooks", [])]
    policies = [d for d in document if d["kind"] == "ValidatingAdmissionPolicy"]
    bindings = [d for d in document if d["kind"] == "ValidatingAdmissionPolicyBinding"]

    if len(configurations) != 1:
        problems.append(f"expected 1 webhook configuration, found {len(configurations)}")
    if sorted(h.get("name") for h in hooks) != sorted(EXPECTED_WEBHOOKS):
        problems.append("webhook names do not match the frozen set")
    if sorted(p["metadata"]["name"] for p in policies) != sorted(EXPECTED_POLICY_BINDINGS):
        problems.append("policy names do not match the frozen set")
    if len(hooks) != 3:
        problems.append(f"expected 3 webhook entries, found {len(hooks)}")
    if len(policies) != 2:
        problems.append(f"expected 2 policies, found {len(policies)}")
    if len(bindings) != 2:
        problems.append(f"expected 2 bindings, found {len(bindings)}")

    ca_values = set()
    for hook in hooks:
        name = hook.get("name")
        bundle = (hook.get("clientConfig") or {}).get("caBundle")
        if not bundle:
            problems.append(f"{name}: caBundle is empty (the webhook would trust nothing)")
        else:
            ca_values.add(bundle)
        if hook.get("failurePolicy") != "Fail":
            problems.append(f"{name}: failurePolicy must be Fail")
        if hook.get("admissionReviewVersions") != ["v1"]:
            problems.append(f"{name}: admissionReviewVersions must be ['v1']")
        if hook.get("sideEffects") != "None":
            problems.append(f"{name}: sideEffects must be None")
        if hook.get("matchPolicy") != "Equivalent":
            problems.append(f"{name}: matchPolicy must be Equivalent")
        if hook.get("timeoutSeconds") != 5:
            problems.append(f"{name}: timeoutSeconds must be 5")
        service = (hook.get("clientConfig") or {}).get("service") or {}
        if {k: service.get(k) for k in SERVICE} != SERVICE:
            problems.append(f"{name}: webhook service endpoint changed")
        if hook.get("rules") != EXPECTED_WEBHOOKS.get(name):
            problems.append(f"{name}: rules no longer cover the frozen resources/operations")
        problems.extend(check_selector(hook.get("namespaceSelector"), owners, name))

    if len(ca_values) > 1:
        problems.append("the three webhooks do not share the same serving CA")

    seen = {}
    for binding in bindings:
        name = binding["metadata"]["name"]
        spec = binding.get("spec") or {}
        if name not in EXPECTED_POLICY_BINDINGS:
            problems.append(f"{name}: unexpected binding name")
            continue
        if spec.get("policyName") != EXPECTED_POLICY_BINDINGS[name]:
            problems.append(f"{name}: must bind {EXPECTED_POLICY_BINDINGS[name]!r}, got {spec.get('policyName')!r}")
        if spec.get("validationActions") != ["Deny"]:
            problems.append(f"{name}: validationActions must be Deny")
        seen.setdefault(spec.get("policyName"), []).append(name)
    for policy_name, binding_name in EXPECTED_POLICY_BINDINGS.items():
        covering = seen.get(policy_name, [])
        if covering != [binding_name]:
            problems.append(f"{policy_name}: expected exactly one binding {binding_name!r}, got {covering}")

    for policy in policies:
        name = policy["metadata"]["name"]
        if policy["spec"].get("failurePolicy") != "Fail":
            problems.append(f"{name}: failurePolicy must be Fail")
        if not policy["spec"].get("validations"):
            problems.append(f"{name}: no validations")
        problems.extend(check_selector(
            policy["spec"].get("matchConstraints", {}).get("namespaceSelector"), owners, name))
    return problems


def check_selector(selector, owners, name):
    problems = []
    selector = selector or {}
    if (selector.get("matchLabels") or {}).get("lab.example/managed-by") != "lab-runtime":
        problems.append(f"{name}: managed-by scope missing")
    expressions = selector.get("matchExpressions") or []
    if len(expressions) != 1:
        problems.append(f"{name}: expected exactly one matchExpression")
        return problems
    expression = expressions[0]
    if expression.get("key") != "lab.example/owner-id":
        problems.append(f"{name}: unexpected expression key")
    if expression.get("operator") != "In":
        problems.append(f"{name}: operator must be In")
    if sorted(expression.get("values") or []) != sorted(owners):
        problems.append(f"{name}: owner set does not match the two verified UUIDs")
    return problems
