#!/bin/sh
# B: admission with the same TLS + public CA ConfigMaps + registration entry.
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
mkdir -p "$out"; chmod 700 "$out"; rm -f "$out/stage-B.yaml" "$out/PLAN.json"
python3 - "$inputs" "$out" "$repo" "$mode" <<'PY'
import json, pathlib, subprocess, sys, yaml
inputs, out, repo, mode = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sys.argv[4]
cfg = yaml.safe_load(open(inputs)) or {}
owners = [str(o) for o in (cfg.get("owners") or [])]
blockers = []
if len(owners) != 2: blockers.append("exactly two owner UUIDs required")
tls = pathlib.Path(str(cfg.get("tlsDir") or ""))
for name in ("ca.crt", "tls.crt", "tls.key"):
    if not (tls/name).is_file(): blockers.append(f"missing {tls/name}")
plan = {"stage": "B", "mode": mode, "owners": owners, "blockers": blockers}
(out/"PLAN.json").write_text(json.dumps(plan, indent=2) + "\n")
if blockers:
    for b in blockers: print("BLOCKED: " + b, file=sys.stderr)
    sys.exit(1)
admit = out/"admission"
argv = ["sh", repo/"deploy/lab-runtime/render-pilot.sh", "--stage", "admission", "--tls-dir", str(tls), "--out", admit]
for o in owners: argv += ["--owner-uuid", o]
res = subprocess.run(argv, capture_output=True, text=True)
if res.returncode:
    print(res.stderr, file=sys.stderr); sys.exit(1)
docs = [d for d in yaml.safe_load_all((admit/"pilot-admission.yaml").read_text()) if d]
ca = (tls/"ca.crt").read_text()
for owner in owners:
    docs.append({"apiVersion": "v1", "kind": "ConfigMap",
                 "metadata": {"name": "lab-coder-ca", "namespace": "coder-u-" + owner,
                              "labels": {"lab.example/managed-by": "lab-bootstrap"}},
                 "data": {"ca.pem": ca}})
plan["objects"] = [(d["kind"], d["metadata"]["name"]) for d in docs]
(out/"PLAN.json").write_text(json.dumps(plan, indent=2) + "\n")
if mode == "apply":
    (out/"stage-B.yaml").write_text(yaml.safe_dump_all(docs, sort_keys=False))
    (out/"stage-B.yaml").chmod(0o600)
    print(f"wrote {out/'stage-B.yaml'} ({len(docs)} objects, private)")
else:
    print(f"plan: {len(docs)} objects; pass --apply to write the private stage-B.yaml")
PY
