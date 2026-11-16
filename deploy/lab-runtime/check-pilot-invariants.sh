#!/bin/sh
# Runtime hardening invariants for the pilot base bundle.
#
#   sh check-pilot-invariants.sh --bundle target/pilot/pilot-base.yaml
#
# Admission scoping/counts are validated separately by validate-pilot-bundle.sh
# against the exact admission/full bundle that will be applied.
set -eu

bundle=""
while [ $# -gt 0 ]; do
  case "$1" in
    --bundle) bundle=$2; shift 2 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$bundle" ] && [ -f "$bundle" ] || { echo "provide --bundle FILE" >&2; exit 2; }

BUNDLE="$bundle" python3 - <<'PY'
import os, sys, yaml

document = [d for d in yaml.safe_load_all(open(os.environ["BUNDLE"])) if d]
ADMISSION = {"ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}
failures = []

def check(ok, message):
    if not ok:
        failures.append(message)

admission = [d for d in document if d["kind"] in ADMISSION]
check(not admission, "the base bundle must not contain admission objects")

for doc in document:
    if doc["kind"] == "ClusterRole":
        for rule in doc.get("rules", []):
            check("*" not in rule.get("verbs", []), f"{doc['metadata']['name']}: wildcard verbs")
        if doc["metadata"]["name"] == "lab-runtime-provisioner":
            resources = {r for rule in doc.get("rules", []) for r in rule.get("resources", [])}
            check("namespaces" not in resources, "provisioner role must not manage namespaces")
            check("resourcequotas" not in resources, "provisioner role must not manage quotas")
            check("rolebindings" not in resources, "provisioner role must not manage rolebindings")

    if doc["kind"] == "Deployment" and doc["metadata"]["name"] == "lab-runtime":
        pod = doc["spec"]["template"]["spec"]
        check(pod.get("hostNetwork") is not True, "runtime deployment uses hostNetwork")
        for volume in pod.get("volumes", []):
            check("hostPath" not in volume, "runtime deployment uses hostPath")
        for container in pod["containers"]:
            sc = container.get("securityContext", {})
            check(sc.get("runAsNonRoot") is not False, f"{container['name']}: runAsNonRoot disabled")
            check(sc.get("readOnlyRootFilesystem") is True, f"{container['name']}: root fs not read-only")
            check(sc.get("allowPrivilegeEscalation") is not True, f"{container['name']}: privilege escalation")

check(any(d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == "lab-runtime" for d in document),
      "runtime NetworkPolicy missing")
check(any(d["kind"] == "PodDisruptionBudget" for d in document), "runtime PDB missing")
check(any(d["kind"] == "ServiceAccount" and d["metadata"]["name"] == "lab-runtime" for d in document),
      "runtime ServiceAccount missing")

if failures:
    for failure in failures:
        print("FAIL: " + failure, file=sys.stderr)
    sys.exit(1)
print(f"runtime invariants OK ({len(document)} objects, no admission objects)")
PY
