#!/bin/sh
# Render the staged platform bundle from explicit W1/W2/W4 producer outputs.
#
#   sh render-platform.sh --stage A --out DIR --coder-inputs FILE --tls-dir DIR
#   sh render-platform.sh --stage C --out DIR --owner-uuid U1 --owner-uuid U2
#   sh render-platform.sh --stage A --out DIR --review-layout
#
# --review-layout is plan-only: it writes stage-<X>.plan.yaml and never the
# deployable stage-<X>.yaml name.
#
# stage-<X>.yaml is written only when every component resolves, every required
# kind/namespace is present, all container and initContainer images are
# digest-pinned, and there is no duplicate object or dangling ServiceAccount or
# PVC reference. Otherwise the apply file is removed, PLAN.json lists the
# blockers and the exit status is non-zero.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH= cd -- "$here/../../.." && pwd)
out=""
stage=""
sources="$here/sources.yaml"
coder_inputs=""
tls_dir=""
owners=""
review_layout=0
existing=""
provenance=""
runtime_image=""

while [ $# -gt 0 ]; do
  case "$1" in
    --stage) stage=$2; shift 2 ;;
    --out) out=$2; shift 2 ;;
    --sources) sources=$2; shift 2 ;;
    --coder-inputs) coder_inputs=$2; shift 2 ;;
    --tls-dir) tls_dir=$2; shift 2 ;;
    --owner-uuid) owners="$owners $2"; shift 2 ;;
    --existing-objects) existing=$2; shift 2 ;;
    --image-provenance) provenance=$2; shift 2 ;;
    --runtime-image) runtime_image=$2; shift 2 ;;
    --review-layout) review_layout=1; shift ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
case "$stage" in A|C) : ;; *) echo "--stage must be A or C" >&2; exit 2 ;; esac
# A failed run must never leave the previous deployable file or a green PLAN
# behind, even when the failure is an early argument/source error.
mkdir -p "$out"
rm -f "$out/stage-$stage.yaml" "$out/PLAN.json"
[ -f "$sources" ] || { echo "sources file not found: $sources" >&2; exit 2; }

OUT="$out" STAGE="$stage" SOURCES="$sources" REPO="$repo" HERE="$here" \
  CODER_INPUTS="$coder_inputs" TLS_DIR="$tls_dir" OWNERS="$owners" REVIEW="$review_layout" \
  EXISTING="$existing" PROVENANCE="$provenance" RUNTIME_IMAGE="$runtime_image" \
  python3 - <<'PY'
import json
import os
import pathlib
import re
import subprocess
import sys

import yaml

repo = pathlib.Path(os.environ["REPO"])
out = pathlib.Path(os.environ["OUT"])
stage = os.environ["STAGE"]
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]
review = os.environ["REVIEW"] == "1"
components = yaml.safe_load(open(os.environ["SOURCES"]))["stages"][stage]

DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
PLACEHOLDER = re.compile(r"REPLACE|replace|example\.invalid|:latest|CHANGEME")

out.mkdir(parents=True, exist_ok=True)
apply_file = out / ("stage-%s.yaml" % stage)
plan_file = out / ("stage-%s.plan.yaml" % stage)
apply_file.unlink(missing_ok=True)

objects = []
blockers = []
report = []

# Pre-existing objects are only accepted with explicit evidence: a YAML list of
# {kind, namespace, name, reason, source}. Nothing is assumed to exist.
existing = []
existing_path = os.environ.get("EXISTING")
if existing_path:
    if not pathlib.Path(existing_path).exists():
        blockers.append(f"existing-objects manifest not found: {existing_path}")
    else:
        existing = yaml.safe_load(open(existing_path)) or []
        for item in existing:
            if not all(k in item for k in ("kind", "name", "reason", "source")):
                blockers.append(f"existing object evidence is incomplete: {item}")
existing_keys = {(i.get("kind"), i.get("namespace"), i.get("name")) for i in existing if isinstance(i, dict)}
existing_secret_keys = {
    (i.get("namespace"), i.get("name")): set(i.get("keys") or [])
    for i in existing
    if isinstance(i, dict) and i.get("kind") == "Secret"
}

# Image provenance: a digest string alone is not provenance. Each image must be
# listed with the source it came from and the same sha256.
image_sources = {}
provenance_path = os.environ.get("PROVENANCE")
if provenance_path:
    if not pathlib.Path(provenance_path).exists():
        blockers.append(f"image provenance manifest not found: {provenance_path}")
    else:
        raw = yaml.safe_load(open(provenance_path)) or {}
        for image, meta in (raw.get("images") or {}).items():
            image_sources[image] = meta


def provenance_ok(image):
    meta = image_sources.get(image)
    if not meta:
        return False
    digest = image.rsplit("@sha256:", 1)[-1]
    return meta.get("sha256") == digest and bool(meta.get("source_ref"))


def run(argv, **kwargs):
    result = subprocess.run([str(a) for a in argv], capture_output=True, text=True, **kwargs)
    if result.returncode != 0:
        blockers.append(" ".join(str(a) for a in argv) + ": " + result.stderr.strip()[:300])
    return result


def documents(text):
    return [d for d in yaml.safe_load_all(text) if d]


def load_file(path):
    return documents(path.read_text())


def rel(path):
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return str(path)


def digest_pinned(image):
    return isinstance(image, str) and bool(DIGEST.search(image)) and not PLACEHOLDER.search(image)


def check_images(component_id, docs):
    for doc in docs:
        if doc.get("kind") not in ("Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "ReplicaSet"):
            continue
        pod = doc["spec"]["template"]["spec"]
        for container in pod.get("containers", []) + pod.get("initContainers", []):
            image = container.get("image")
            if not digest_pinned(image):
                blockers.append("%s: unresolved or unpinned image %r in %s/%s"
                                % (component_id, image, doc["kind"], doc["metadata"]["name"]))
            elif not provenance_ok(image):
                blockers.append("%s: image %r has no verified provenance entry in %s/%s"
                                % (component_id, image, doc["kind"], doc["metadata"]["name"]))


for component in components:
    component_id = component["id"]
    entry = {"id": component_id, "owner": component.get("owner"), "objects": 0, "source": None}
    kinds_needed = set(component.get("kinds") or [])
    component_docs = []

    if "generated" in component:
        generator = component["generated"]
        target = out / generator
        if generator == "runtime-base":
            entry["source"] = "render-pilot --stage base"
            result = run(["sh", repo / "deploy/lab-runtime/render-pilot.sh", "--stage", "base", "--out", target])
            if result.returncode == 0:
                component_docs = load_file(target / "pilot-base.yaml")
                override = os.environ.get("RUNTIME_IMAGE")
                if override:
                    for doc in component_docs:
                        if doc.get("kind") in ("Deployment", "StatefulSet", "DaemonSet"):
                            for container in doc["spec"]["template"]["spec"].get("containers", []):
                                if "/lab-runtime:" in (container.get("image") or ""):
                                    container["image"] = override
        elif generator == "runtime-tls":
            if not os.environ["TLS_DIR"]:
                blockers.append("runtime-tls: --tls-dir is required (the Deployment mounts lab-runtime-webhook-tls)")
            else:
                entry["source"] = os.environ["TLS_DIR"]
                result = run(["sh", repo / "deploy/lab-runtime/certs/secret.sh", os.environ["TLS_DIR"]])
                if result.returncode == 0:
                    component_docs = documents(result.stdout)
        elif generator == "coder":
            if not os.environ["CODER_INPUTS"]:
                blockers.append("coder: --coder-inputs is required (image digest, provenance, origin, wildcard)")
            else:
                target.mkdir(parents=True, exist_ok=True)
                entry["source"] = rel(pathlib.Path(os.environ["CODER_INPUTS"]))
                result = run(["sh", repo / "deploy/coder-candidate/render.sh", "--inputs",
                              os.environ["CODER_INPUTS"], "--out", target / "coder.yaml"])
                if result.returncode == 0:
                    component_docs = load_file(target / "coder.yaml")
        elif generator == "admission":
            entry["source"] = "render-pilot --stage admission"
            if len(owners) != 2:
                blockers.append("admission: exactly two --owner-uuid values are required")
            else:
                argv = ["sh", repo / "deploy/lab-runtime/render-pilot.sh", "--stage", "admission",
                        "--out", target, "--tls-dir", os.environ["TLS_DIR"] or str(out / "tls")]
                for owner in owners:
                    argv += ["--owner-uuid", owner]
                result = run(argv)
                if result.returncode == 0:
                    component_docs = load_file(target / "pilot-admission.yaml")
        else:
            blockers.append("%s: unknown generator %r" % (component_id, generator))
    else:
        paths = [repo / p for p in component["paths"]]
        missing = [rel(p) for p in paths if not p.exists()]
        if missing:
            blockers.append("%s (%s): missing %s" % (component_id, component.get("owner"), ", ".join(missing)))
        for path in paths:
            if not path.exists():
                continue
            entry["source"] = rel(path)
            if path.is_dir():
                result = run(["kubectl", "kustomize", path])
                if result.returncode == 0:
                    component_docs.extend(documents(result.stdout))
            else:
                component_docs.extend(load_file(path))

    kinds_present = {d.get("kind") for d in component_docs}
    skipped = kinds_needed - kinds_present
    if skipped:
        blockers.append("%s: missing required kinds %s" % (component_id, sorted(skipped)))
    expected_ns = component.get("namespace")
    if expected_ns:
        for doc in component_docs:
            ns = doc["metadata"].get("namespace")
            if ns is not None and ns != expected_ns:
                blockers.append("%s: %s/%s is in %r, expected %r"
                                % (component_id, doc["kind"], doc["metadata"]["name"], ns, expected_ns))
    for kind, names in (component.get("names") or {}).items():
        present = {d["metadata"]["name"] for d in component_docs if d.get("kind") == kind}
        for name in names:
            if name not in present:
                blockers.append("%s: expected %s/%s, found %s" % (component_id, kind, name, sorted(present) or "none"))
    check_images(component_id, component_docs)
    entry["objects"] = len(component_docs)
    entry["kinds"] = sorted(kinds_present)
    objects.extend(component_docs)
    report.append(entry)

seen = {}
service_accounts = {(d["metadata"].get("namespace"), d["metadata"]["name"]) for d in objects if d["kind"] == "ServiceAccount"}
pvcs = {(d["metadata"].get("namespace"), d["metadata"]["name"]) for d in objects if d["kind"] == "PersistentVolumeClaim"}
for doc in objects:
    key = (doc["kind"], doc["metadata"].get("namespace"), doc["metadata"]["name"])
    if key in seen:
        blockers.append("duplicate object %s" % (key,))
    seen[key] = True
    if doc["kind"] in ("Deployment", "StatefulSet", "DaemonSet", "Job"):
        pod = doc["spec"]["template"]["spec"]
        sa = pod.get("serviceAccountName")
        if sa and sa != "default" and (doc["metadata"].get("namespace"), sa) not in service_accounts:
            blockers.append("%s/%s: ServiceAccount %r is not in the bundle" % (doc["kind"], doc["metadata"]["name"], sa))
        for volume in pod.get("volumes", []):
            claim = (volume.get("persistentVolumeClaim") or {}).get("claimName")
            if claim and (doc["metadata"].get("namespace"), claim) not in pvcs:
                blockers.append("%s/%s: PVC %r is not in the bundle" % (doc["kind"], doc["metadata"]["name"], claim))

# Namespaces must exist in the bundle or be backed by explicit evidence, and
# every Secret reference must resolve to a bundle Secret (with the referenced
# keys) or to an evidenced existing Secret.
namespaces = {d["metadata"]["name"] for d in objects if d["kind"] == "Namespace"}
bundle_secrets = {}
for doc in objects:
    if doc["kind"] == "Secret":
        keys = set((doc.get("data") or {}).keys()) | set((doc.get("stringData") or {}).keys())
        bundle_secrets[(doc["metadata"].get("namespace"), doc["metadata"]["name"])] = keys

for doc in objects:
    ns = doc["metadata"].get("namespace")
    if ns is None:
        continue
    if ns not in namespaces and ("Namespace", None, ns) not in existing_keys:
        blockers.append("%s/%s: Namespace %r does not exist and has no evidence entry"
                        % (doc["kind"], doc["metadata"]["name"], ns))
    if doc["kind"] not in ("Deployment", "StatefulSet", "DaemonSet", "Job"):
        continue
    pod = doc["spec"]["template"]["spec"]
    refs = []
    for container in pod.get("containers", []) + pod.get("initContainers", []):
        for item in container.get("envFrom", []):
            if "secretRef" in item:
                refs.append((item["secretRef"].get("name"), None))
        for item in container.get("env", []):
            source = (item.get("valueFrom") or {}).get("secretKeyRef")
            if source:
                refs.append((source.get("name"), source.get("key")))
    for volume in pod.get("volumes", []):
        name = (volume.get("secret") or {}).get("secretName")
        if name:
            refs.append((name, None))
    for name in pod.get("imagePullSecrets", []) or []:
        if isinstance(name, dict):
            refs.append((name.get("name"), None))
    for name, key in refs:
        if not name:
            continue
        if (ns, name) in bundle_secrets:
            if key and key not in bundle_secrets[(ns, name)]:
                blockers.append("%s/%s: Secret %r has no key %r"
                                % (doc["kind"], doc["metadata"]["name"], name, key))
        elif (ns, name) in existing_secret_keys:
            declared = existing_secret_keys[(ns, name)]
            if key and key not in declared:
                blockers.append("%s/%s: evidenced Secret %r does not declare key %r"
                                % (doc["kind"], doc["metadata"]["name"], name, key))
            # A whole-Secret volume/envFrom has no explicit key to compare; the
            # evidence entry itself is the verification for those references.
        else:
            blockers.append("%s/%s: Secret %r is not in the bundle and has no evidence entry"
                            % (doc["kind"], doc["metadata"]["name"], name))

if stage == "A":
    def first(predicate):
        return next((i for i, d in enumerate(objects) if predicate(d)), -1)
    secret_at = first(lambda d: d["kind"] == "Secret" and d["metadata"]["name"] == "lab-runtime-webhook-tls")
    runtime_at = first(lambda d: d["kind"] == "Deployment" and d["metadata"]["name"] == "lab-runtime")
    if secret_at < 0:
        blockers.append("stage A must include the lab-runtime-webhook-tls Secret")
    if runtime_at < 0:
        blockers.append("stage A must include the lab-runtime Deployment")
    if secret_at >= 0 and runtime_at >= 0 and secret_at > runtime_at:
        blockers.append("the TLS Secret must precede the runtime Deployment")
    if not any(d["kind"] == "Secret" and d["metadata"]["name"] == "lab-runtime-policy-token" for d in objects)             and ("Secret", "lab-runtime-system", "lab-runtime-policy-token") not in existing_keys:
        blockers.append("stage A needs W2's lab-runtime-policy-token Secret (in the bundle or as evidenced input)")

plan_doc = {
    "stage": stage,
    "review_layout": review,
    "objects": len(objects),
    "deployable": not blockers and not review,
    "blockers": blockers,
    "components": report,
}
(out / "PLAN.json").write_text(json.dumps(plan_doc, indent=2) + "\n")

if review:
    plan_file.write_text(yaml.safe_dump_all(objects, sort_keys=False))
    for blocker in blockers:
        print("BLOCKED: " + blocker, file=sys.stderr)
    print("plan-only layout written to %s (%d objects, deployable=%s)"
          % (plan_file, len(objects), plan_doc["deployable"]))
    sys.exit(0)

if blockers:
    for blocker in blockers:
        print("BLOCKED: " + blocker, file=sys.stderr)
    print("stage %s: %d blocker(s); no apply file written" % (stage, len(blockers)), file=sys.stderr)
    sys.exit(1)

apply_file.write_text(yaml.safe_dump_all(objects, sort_keys=False))
print("wrote %s (%d objects from %d components)" % (apply_file, len(objects), len(components)))
PY
