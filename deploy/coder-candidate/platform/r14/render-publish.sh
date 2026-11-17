#!/bin/sh
# B: same-TLS admission + public CA ConfigMap + template/version registration + CPU runbook.
#   sh render-publish.sh --inputs FILE --out DIR [--plan|--apply]
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd); repo=$(CDPATH= cd -- "$here/../../../.." && pwd)
inputs=""; out=""; mode=plan
while [ $# -gt 0 ]; do case "$1" in
  --inputs) inputs=$2; shift 2;; --out) out=$2; shift 2;;
  --plan) mode=plan; shift;; --apply) mode=apply; shift;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$inputs" ] && [ -f "$inputs" ] || { echo "provide --inputs FILE" >&2; exit 2; }
[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
mkdir -p "$out"; rm -f "$out/stage-B.yaml" "$out/PLAN.json"
python3 - "$inputs" "$out" "$repo" "$mode" <<'PY'
import json, pathlib, subprocess, sys, yaml
inputs, out, repo, mode = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sys.argv[4]
cfg = yaml.safe_load(open(inputs)) or {}
owners = cfg.get("owners") or []
blockers = [f"missing input: {k}" for k in ("owners", "tlsDir") if not cfg.get(k)]
if len(owners) != 2: blockers.append("exactly two owner UUIDs required")
tls = pathlib.Path(cfg.get("tlsDir", ""))
for name in ("ca.crt", "tls.crt", "tls.key"):
    if not (tls/name).exists(): blockers.append(f"missing {tls/name}")
doc = {"stage": "B", "mode": mode, "owners": owners, "blockers": blockers,
       "steps": ["admission --tls-dir (same CA as stage A)", "coder_ca ConfigMap in the namespace",
                 "template-import --mode acl|free-gate with CA", "CPU create/stop/rebuild + negatives"]}
(pathlib.Path(out) / "PLAN.json").write_text(json.dumps(doc, indent=2) + "\n")
if blockers:
    for b in blockers: print("BLOCKED: " + b, file=sys.stderr)
    sys.exit(1)
res = subprocess.run(["sh", repo/"deploy/lab-runtime/render-pilot.sh", "--stage", "admission",
                      "--tls-dir", str(tls), "--out", out] + sum([["--owner-uuid", o] for o in owners], []),
                     capture_output=True, text=True)
if res.returncode:
    print(res.stderr, file=sys.stderr); sys.exit(1)
src = pathlib.Path(out)/"pilot-admission.yaml"
if mode == "apply":
    (pathlib.Path(out)/"stage-B.yaml").write_text(src.read_text())
    print(f"wrote {out/'stage-B.yaml'}")
else:
    print(f"plan: {src} (pass --apply to write stage-B.yaml)")
PY
