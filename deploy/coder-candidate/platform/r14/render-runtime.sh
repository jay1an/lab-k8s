#!/bin/sh
# A: runtime base + RBAC/network + Namespace status wiring for the two owners.
#   sh render-runtime.sh --inputs FILE --out DIR [--plan|--apply]
# Default is --plan. --apply only writes rendered files; it never contacts a cluster.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd); repo=$(CDPATH= cd -- "$here/../../../.." && pwd)
inputs=""; out=""; mode=plan
while [ $# -gt 0 ]; do case "$1" in
  --inputs) inputs=$2; shift 2;; --out) out=$2; shift 2;;
  --plan) mode=plan; shift;; --apply) mode=apply; shift;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$inputs" ] && [ -f "$inputs" ] || { echo "provide --inputs FILE" >&2; exit 2; }
[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
mkdir -p "$out"; rm -f "$out/stage-A.yaml" "$out/PLAN.json"
python3 - "$inputs" "$out" "$repo" "$mode" <<'PY'
import json, pathlib, subprocess, sys, yaml
inputs, out, repo, mode = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sys.argv[4]
cfg = yaml.safe_load(open(inputs)) or {}
required = ["owners", "coderOrigin", "coderInternal", "policyInternal", "runtimeImage", "runtimePack", "tlsDir"]
blockers = [f"missing input: {k}" for k in required if not cfg.get(k)]
owners = cfg.get("owners") or []
if len(owners) != 2 or len(set(owners)) != 2:
    blockers.append("owners must be exactly two distinct UUIDs")
if "REPLACE" in str(cfg.get("runtimeImage", "")):
    blockers.append("runtimeImage still a placeholder")
doc = {"stage": "A", "mode": mode, "owners": owners, "blockers": blockers,
       "components": {"runtime": "render-pilot --stage base", "admissionOwnerScope": "webhook + controller --pilot-owners"}}
(pathlib.Path(out) / "PLAN.json").write_text(json.dumps(doc, indent=2) + "\n")
if blockers:
    for b in blockers: print("BLOCKED: " + b, file=sys.stderr)
    sys.exit(1)
res = subprocess.run(["sh", repo/"deploy/lab-runtime/render-pilot.sh", "--stage", "base", "--out", out],
                     capture_output=True, text=True)
if res.returncode:
    print(res.stderr, file=sys.stderr); sys.exit(1)
base = pathlib.Path(out)/"pilot-base.yaml"
if mode == "apply":
    (pathlib.Path(out)/"stage-A.yaml").write_text(base.read_text())
    print(f"wrote {out/'stage-A.yaml'}")
else:
    print(f"plan: {base} (pass --apply to write stage-A.yaml)")
PY
