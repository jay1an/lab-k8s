#!/bin/sh
# A: render the pilot Runtime bundle and, with --apply, write a private stage file.
#   sh render-runtime.sh --inputs FILE --out DIR [--plan|--apply]
# Inputs: owners (2 UUIDs), coderOrigin, policyInternal, runtimeImage (digest),
# runtimePack, tlsDir (ca.crt/tls.crt/tls.key), policyTokenSecret, maintenanceRBAC.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd); repo=$(CDPATH= cd -- "$here/../../../.." && pwd)
inputs=""; out=""; mode=plan
while [ $# -gt 0 ]; do case "$1" in
  --inputs) inputs=$2; shift 2;; --out) out=$2; shift 2;;
  --plan) mode=plan; shift;; --apply) mode=apply; shift;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$inputs" ] && [ -f "$inputs" ] || { echo "provide --inputs FILE" >&2; exit 2; }
[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
mkdir -p "$out"; chmod 700 "$out"; rm -f "$out/stage-A.yaml" "$out/PLAN.json"
python3 - "$inputs" "$out" "$repo" "$mode" <<'PY'
import json, pathlib, re, subprocess, sys, yaml
inputs, out, repo, mode = sys.argv[1], pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sys.argv[4]
cfg = yaml.safe_load(open(inputs)) or {}
uuid = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
digest = re.compile(r"@sha256:[0-9a-f]{64}$")
blockers = []
owners = [str(o) for o in (cfg.get("owners") or [])]
if len(owners) != 2 or len(set(owners)) != 2 or not all(uuid.match(o) for o in owners):
    blockers.append("owners must be exactly two distinct UUID v4 ids")
image = str(cfg.get("runtimeImage") or "")
if not digest.search(image) or "REPLACE" in image:
    blockers.append("runtimeImage must be a digest-pinned image, not a placeholder")
if not str(cfg.get("coderOrigin", "")).startswith("https://"):
    blockers.append("coderOrigin must be https")
policy = str(cfg.get("policyInternal") or "")
if not policy.startswith("http://") or not policy.endswith(":8100"):
    blockers.append("policyInternal must be the internal http listener on :8100")
tls = pathlib.Path(str(cfg.get("tlsDir") or ""))
for name in ("ca.crt", "tls.crt", "tls.key"):
    if not (tls / name).is_file():
        blockers.append(f"missing {tls / name}")
if not re.match(r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", str(cfg.get("policyTokenSecret") or "")):
    blockers.append("policyTokenSecret must be a Secret name")
rbac = pathlib.Path(str(cfg.get("maintenanceRBAC") or ""))
if not rbac.is_file():
    blockers.append("maintenanceRBAC file (W1 maintenance SA/Role/Binding) is required for stage A")
plan = {"stage": "A", "mode": mode, "owners": owners, "runtimeImage": image,
        "policyInternal": policy, "tlsDir": str(tls), "blockers": blockers}
(out / "PLAN.json").write_text(json.dumps(plan, indent=2) + "\n")
if blockers:
    for b in blockers: print("BLOCKED: " + b, file=sys.stderr)
    sys.exit(1)

base_dir = out / "runtime-base"
res = subprocess.run(["sh", repo/"deploy/lab-runtime/render-pilot.sh", "--stage", "base", "--out", base_dir],
                     capture_output=True, text=True)
if res.returncode:
    print(res.stderr, file=sys.stderr); sys.exit(1)
docs = [d for d in yaml.safe_load_all((base_dir/"pilot-base.yaml").read_text()) if d]
for doc in docs:
    if doc.get("kind") == "Deployment" and doc["metadata"]["name"] == "lab-runtime":
        container = doc["spec"]["template"]["spec"]["containers"][0]
        container["image"] = image
        args = container.setdefault("args", [])
        args[:] = [a for a in args if not a.startswith(("--policy-url=", "--pilot-owners="))]
        args.append("--policy-url=" + policy)
        args.append("--pilot-owners=" + ",".join(owners))
        for volume in doc["spec"]["template"]["spec"].get("volumes", []):
            secret = volume.get("secret") or {}
            if secret.get("secretName") == "lab-runtime-policy-token":
                secret["secretName"] = cfg["policyTokenSecret"]
tls_secret = subprocess.run(["sh", repo/"deploy/lab-runtime/certs/secret.sh", str(tls)],
                            capture_output=True, text=True)
if tls_secret.returncode:
    print(tls_secret.stderr, file=sys.stderr); sys.exit(1)
docs.extend([d for d in yaml.safe_load_all(tls_secret.stdout) if d])
docs.extend([d for d in yaml.safe_load_all(rbac.read_text()) if d])
plan["objects"] = [(d["kind"], d["metadata"]["name"]) for d in docs]
(out / "PLAN.json").write_text(json.dumps(plan, indent=2) + "\n")
if mode == "apply":
    (out / "stage-A.yaml").write_text(yaml.safe_dump_all(docs, sort_keys=False))
    (out / "stage-A.yaml").chmod(0o600)
    print(f"wrote {out/'stage-A.yaml'} ({len(docs)} objects, private)")
else:
    print(f"plan: {len(docs)} objects; pass --apply to write the private stage-A.yaml")
PY
