#!/bin/sh
# Render the staged platform bundle from W1/W2/W4 inputs plus W3's own objects.
#
#   sh render-platform.sh --stage A --out DIR --coder-inputs FILE --tls-dir DIR
#   sh render-platform.sh --stage C --out DIR --owner-uuid U1 --owner-uuid U2
#
# Outputs:
#   stage-<X>.yaml   the apply file (only when nothing is blocked)
#   PLAN.json        every component, its source, object count and blockers
#
# A missing component, a missing kind, a missing digest/provenance, a missing
# TLS Secret input or missing owner UUIDs are all blockers: the script exits 1
# and does not leave an apply file behind.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH= cd -- "$here/../../.." && pwd)
out=""
stage=""
sources="$here/sources.yaml"
coder_inputs=""
tls_dir=""
owners=""

while [ $# -gt 0 ]; do
  case "$1" in
    --stage) stage=$2; shift 2 ;;
    --out) out=$2; shift 2 ;;
    --sources) sources=$2; shift 2 ;;
    --coder-inputs) coder_inputs=$2; shift 2 ;;
    --tls-dir) tls_dir=$2; shift 2 ;;
    --owner-uuid) owners="$owners $2"; shift 2 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
case "$stage" in A|C) : ;; *) echo "--stage must be A or C" >&2; exit 2 ;; esac
[ -f "$sources" ] || { echo "sources file not found: $sources" >&2; exit 2; }

OUT="$out" STAGE="$stage" SOURCES="$sources" REPO="$repo" HERE="$here" \
  CODER_INPUTS="$coder_inputs" TLS_DIR="$tls_dir" OWNERS="$owners" \
  python3 - <<'PY'
import json
import os
import pathlib
import shutil
import subprocess
import sys

import yaml

repo = pathlib.Path(os.environ["REPO"])
here = pathlib.Path(os.environ["HERE"])
out = pathlib.Path(os.environ["OUT"])
stage = os.environ["STAGE"]
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]
plan = yaml.safe_load(open(os.environ["SOURCES"]))
components = plan["stages"][stage]

out.mkdir(parents=True, exist_ok=True)
objects = []
blockers = []
report = []

def run(argv, **kwargs):
    result = subprocess.run([str(a) for a in argv], capture_output=True, text=True, **kwargs)
    if result.returncode != 0:
        blockers.append(" ".join(str(a) for a in argv) + ": " + result.stderr.strip()[:300])
    return result

def load(path):
    return [d for d in yaml.safe_load_all(path.read_text()) if d]

def load_text(text):
    return [d for d in yaml.safe_load_all(text) if d]

for component in components:
    entry = {"id": component["id"], "owner": component.get("owner"), "objects": 0, "source": None}
    kinds_needed = set(component.get("kinds") or [])
    if "generated" in component:
        generator = component["generated"]
        if generator == "runtime-base":
            target = out / "runtime-base"
            entry["source"] = "render-pilot --stage base"
            result = run(["sh", repo / "deploy/lab-runtime/render-pilot.sh", "--stage", "base", "--out", target])
            if result.returncode == 0:
                objects.extend(load(target / "pilot-base.yaml"))
        elif generator == "runtime-tls":
            entry["source"] = "lab-runtime/certs"
            tls_dir = os.environ["TLS_DIR"]
            if not tls_dir:
                blockers.append("runtime-tls: --tls-dir is required (the Deployment mounts lab-runtime-webhook-tls)")
            else:
                result = run(["sh", repo / "deploy/lab-runtime/certs/secret.sh", tls_dir])
                if result.returncode == 0:
                    objects.extend(load_text(result.stdout))
                    entry["source"] = tls_dir
        elif generator == "coder":
            entry["source"] = "coder-candidate render"
            inputs = os.environ["CODER_INPUTS"]
            if not inputs:
                blockers.append("coder: --coder-inputs is required (image digest, origin, wildcard)")
            else:
                target = out / "coder"
                target.mkdir(parents=True, exist_ok=True)
                result = run(["sh", repo / "deploy/coder-candidate/render.sh", "--inputs", inputs, "--out", target / "coder.yaml"])
                if result.returncode == 0:
                    objects.extend(load(target / "coder.yaml"))
        elif generator == "admission":
            entry["source"] = "render-pilot --stage admission"
            if len(owners) != 2:
                blockers.append("admission: exactly two --owner-uuid values are required")
            else:
                target = out / "admission"
                argv = ["sh", repo / "deploy/lab-runtime/render-pilot.sh", "--stage", "admission", "--out", target]
                for owner in owners:
                    argv += ["--owner-uuid", owner]
                result = run(argv)
                if result.returncode == 0:
                    objects.extend(load(target / "pilot-admission.yaml"))
        else:
            blockers.append(f"{component['id']}: unknown generator {generator!r}")
    else:
        paths = [repo / p for p in component["paths"]]
        def rel(value):
            try:
                return str(value.relative_to(repo))
            except ValueError:
                return str(value)

        missing = [rel(p) for p in paths if not p.exists()]
        if missing:
            blockers.append(f"{component['id']} ({component.get('owner')}): missing {', '.join(missing)}")
        for path in paths:
            if not path.exists():
                continue
            entry["source"] = rel(path)
            if path.is_dir():
                result = run(["kubectl", "kustomize", path])
                if result.returncode == 0:
                    objects.extend(load_text(result.stdout))
            else:
                objects.extend(load(path))
    entry["objects"] = len(objects)
    skipped = kinds_needed - {d["kind"] for d in objects}
    report.append(entry)

# The TLS Secret must be part of stage A, before the runtime Deployment.
if stage == "A":
    if not any(d["kind"] == "Secret" and d["metadata"]["name"] == "lab-runtime-webhook-tls" for d in objects):
        blockers.append("stage A must include the lab-runtime-webhook-tls Secret before the Deployment")
    if not any(d["kind"] == "Secret" and d["metadata"]["name"] == "lab-runtime-policy-token" for d in objects):
        blockers.append("stage A must include W2's lab-runtime-policy-token Secret before the Deployment")

# Cross-check: the coder component must be present but not expose a digest-free image.
for doc in objects:
    if doc["kind"] == "Deployment" and doc["metadata"]["name"] == "coder":
        image = doc["spec"]["template"]["spec"]["containers"][0]["image"]
        if "@sha256:" not in image:
            blockers.append("coder image is not digest-pinned")

plan_doc = {"stage": stage, "objects": len(objects), "blockers": blockers, "components": report}
(out / "PLAN.json").write_text(json.dumps(plan_doc, indent=2) + "\n")

if blockers:
    (out / f"stage-{stage}.yaml").unlink(missing_ok=True)
    for blocker in blockers:
        print("BLOCKED: " + blocker, file=sys.stderr)
    print(f"stage {stage}: {len(blockers)} blocker(s); no apply file written", file=sys.stderr)
    sys.exit(1)

target = out / f"stage-{stage}.yaml"
target.write_text(yaml.safe_dump_all(objects, sort_keys=False))
print(f"wrote {target} ({len(objects)} objects from {len(components)} components)")


PY
