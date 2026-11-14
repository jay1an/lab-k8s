#!/bin/sh
# Static scheduling check: the runtime pack PV, the Coder pod and the volume
# mount must agree. Read-only; no cluster calls.
#
#   sh check-scheduling.sh [--repo DIR] [--pv FILE] [--candidate FILE]
#                          [--control-node NAME] [--taint-kind control-plane]
#
# Defaults:
#   repo      = two directories above this script
#   pv        = deploy/candidate-artifacts/runtime-pvc.yaml  (W1, read-only input)
#   candidate = rendered candidate YAML (deploy/coder-candidate/render.sh --out)
#
# What it proves without applying anything:
#   * W1 PV claimRef and the pod claimName use the same namespace/name;
#   * every node the PV can bind to is reachable by the pod's tolerations
#     (a local PV pinned to a tainted control node needs a matching toleration);
#   * the volume is mounted read-only at /opt/lab/runtime with the runtime pack
#     helper/terraform paths.
# It cannot prove the kube-scheduler will actually place the pod: that needs the
# candidate cluster.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH= cd -- "$here/../.." && pwd)
pv="$repo/deploy/candidate-artifacts/runtime-pvc.yaml"
candidate=""
control_node="lab-control-01"

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) repo=$2; shift 2 ;;
    --pv) pv=$2; shift 2 ;;
    --candidate) candidate=$2; shift 2 ;;
    --control-node) control_node=$2; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -f "$pv" ] || { echo "missing W1 PV/PVC input: $pv" >&2; exit 1; }
[ -n "$candidate" ] || { echo "provide --candidate <rendered.yaml>" >&2; exit 2; }
[ -f "$candidate" ] || { echo "candidate file not found: $candidate" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }

PV="$pv" CANDIDATE="$candidate" CONTROL_NODE="$control_node" python3 - <<'PY'
import os
import sys
import yaml

pv_doc = [d for d in yaml.safe_load_all(open(os.environ["PV"])) if d]
cand = [d for d in yaml.safe_load_all(open(os.environ["CANDIDATE"])) if d]

volume = next((d for d in pv_doc if d["kind"] == "PersistentVolume"), None)
claim = next((d for d in pv_doc if d["kind"] == "PersistentVolumeClaim"), None)
if volume is None or claim is None:
    print("FAIL: W1 input must contain both the PV and the PVC", file=sys.stderr)
    sys.exit(1)

dep = next((d for d in cand if d["kind"] == "Deployment"), None)
if dep is None:
    print("FAIL: candidate has no Deployment", file=sys.stderr)
    sys.exit(1)
pod = dep["spec"]["template"]["spec"]

pv_name = volume["metadata"]["name"]
pv_ns = volume["spec"].get("claimRef", {}).get("namespace")
pv_claim = volume["spec"].get("claimRef", {}).get("name")
claim_ns = claim["metadata"]["namespace"]
claim_name = claim["metadata"]["name"]
claim_volume = claim["spec"].get("volumeName")

volumes = [v for v in pod.get("volumes", []) if "persistentVolumeClaim" in v]
mounted = {}
for container in pod.get("containers", []):
    for m in container.get("volumeMounts", []):
        mounted[m["name"]] = m

failures = []
if not (pv_ns == claim_ns == dep["metadata"]["namespace"]):
    failures.append(f"namespace mismatch: PV claimRef={pv_ns} PVC={claim_ns} Deployment={dep['metadata']['namespace']}")
if pv_claim != claim_name:
    failures.append(f"claimRef points at {pv_claim!r} but the PVC is {claim_name!r}")
if claim_volume != pv_name:
    failures.append(f"PVC volumeName is {claim_volume!r} but the PV is {pv_name!r}")
runtime_vol = next((v for v in volumes if v["name"] == "runtime"), None)
if runtime_vol is None:
    failures.append("the candidate has no runtime PVC volume")
else:
    used = runtime_vol["persistentVolumeClaim"]["claimName"]
    if used != claim_name:
        failures.append(f"pod mounts claim {used!r} but W1 PVC is {claim_name!r}")
    if not runtime_vol["persistentVolumeClaim"].get("readOnly"):
        failures.append("the runtime pack volume is not mounted readOnly")
mount = mounted.get("runtime")
if mount is None:
    failures.append("runtime volume is not mounted")
else:
    if mount.get("mountPath") != "/opt/lab/runtime":
        failures.append(f"runtime mountPath is {mount.get('mountPath')!r}, expected /opt/lab/runtime")
    if not mount.get("readOnly"):
        failures.append("runtime mount is not readOnly")

# Local PV pinning: every hostname in the PV nodeAffinity must be schedulable.
pinned = []
affinity = (volume["spec"].get("nodeAffinity") or {}).get("required", {})
for term in affinity.get("nodeSelectorTerms", []):
    for expr in term.get("matchExpressions", []):
        if expr.get("key") == "kubernetes.io/hostname" and expr.get("operator") == "In":
            pinned.extend(expr.get("values", []))

tolerations = pod.get("tolerations", [])
def tolerates_control_plane():
    for t in tolerations:
        key = t.get("key", "")
        effect = t.get("effect", "NoSchedule")
        op = t.get("operator", "Equal")
        if effect != "NoSchedule":
            continue
        if key in ("node-role.kubernetes.io/control-plane", "node-role.kubernetes.io/master"):
            if op == "Exists" or t.get("value") == "true":
                return True
        if key in ("", None) and op == "Exists":
            return True
    return False

control = os.environ["CONTROL_NODE"]
if control in pinned:
    if not tolerates_control_plane():
        failures.append(
            "the PV is pinned to %s, which carries "
            "node-role.kubernetes.io/control-plane:NoSchedule, but the pod has no matching toleration" % control)

# Runtime pack interface: helper and terraform live on the mounted pack. The
# paths are projected through the ConfigMap, not the pod env.
env = {}
configmap = next((d for d in cand if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "coder-env"), None)
if configmap is not None:
    env.update(configmap.get("data", {}))
for e in pod["containers"][0].get("env", []):
    if "value" in e:
        env[e["name"]] = e["value"]
if env.get("LAB_POLICY_HELPER_PATH") != "/opt/lab/runtime/bin/lab-policy-helper":
    failures.append("LAB_POLICY_HELPER_PATH must point at the mounted pack helper")
if env.get("TF_CLI_CONFIG_FILE") != "/opt/lab/runtime/terraformrc":
    failures.append("TF_CLI_CONFIG_FILE must point at the mounted pack terraformrc")

if failures:
    for f in failures:
        print("FAIL: " + f, file=sys.stderr)
    sys.exit(1)

print("scheduling contract OK")
print(f"  PV {pv_name} pinned to {pinned or 'any node'}")
print(f"  claim {claim_ns}/{claim_name} mounted readOnly at /opt/lab/runtime")
print(f"  control-plane toleration: {tolerates_control_plane()}")
PY
