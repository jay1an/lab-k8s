#!/bin/sh
# Render the pilot admission bundle: exactly two verified test identities.
#
# The base kustomization still contains unscoped admission objects. Applying
# that base and then overwriting it would leave a window with a global,
# fail-closed webhook. This renderer therefore emits the complete pilot
# deployment in one of two shapes, and never a half-scoped file:
#
#   --stage base        runtime only, WITHOUT any admission object
#                       (usable before the test identities exist)
#   --stage admission    only the scoped webhook + 2 VAPs + 2 bindings
#   --stage full        base + admission in one bundle
#
# Admission rendering requires exactly two distinct canonical UUID v4 owner
# ids; anything else is refused. There is no "match everything" fallback.
#
#   sh render-pilot.sh --stage base --out DIR
#   sh render-pilot.sh --stage admission --owner-uuid U1 --owner-uuid U2 --out DIR
#
# It only writes local files and never applies anything.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
out=""
stage=""
owners=""
tls_dir=""

while [ $# -gt 0 ]; do
  case "$1" in
    --owner-uuid) [ $# -ge 2 ] || { echo "--owner-uuid needs a value" >&2; exit 2; }; owners="$owners $2"; shift 2 ;;
    --out) [ $# -ge 2 ] || { echo "--out needs a directory" >&2; exit 2; }; out=$2; shift 2 ;;
    --stage) [ $# -ge 2 ] || { echo "--stage needs base|admission|full" >&2; exit 2; }; stage=$2; shift 2 ;;
    --tls-dir) [ $# -ge 2 ] || { echo "--tls-dir needs a directory" >&2; exit 2; }; tls_dir=$2; shift 2 ;;
    -h|--help) sed -n '2,23p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -n "$out" ] || { echo "provide --out DIR" >&2; exit 2; }
# A failed or partial run must never leave an old executable bundle behind.
case "$stage" in
  base) rm -f "$out/pilot-base.yaml" ;;
  admission) rm -f "$out/pilot-admission.yaml" ;;
  full) rm -f "$out/pilot-bundle.yaml" ;;
esac
case "$stage" in base|admission|full) : ;; *) echo "--stage must be base, admission or full" >&2; exit 2 ;; esac
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }

BASE="$here" OUT="$out" STAGE="$stage" OWNERS="$owners" TLS_DIR="$tls_dir" python3 - <<'PY'
import os
import re
import subprocess
import sys
import pathlib
import yaml

base = pathlib.Path(os.environ["BASE"])
out = pathlib.Path(os.environ["OUT"])
stage = os.environ["STAGE"]
owners = [o.strip() for o in os.environ["OWNERS"].split() if o.strip()]

# Canonical UUID v4 only: version nibble 4, variant 8/9/a/b, not all zeros.
UUID_V4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)

def validate_owners():
    if len(owners) != 2:
        print(f"refusing to render: exactly two owner UUIDs are required, got {len(owners)}", file=sys.stderr)
        return False
    if len(set(owners)) != 2:
        print("refusing to render: the two owner UUIDs must differ", file=sys.stderr)
        return False
    for owner in owners:
        if not UUID_V4.match(owner) or owner == "00000000-0000-0000-0000-000000000000":
            print(f"refusing to render: {owner!r} is not a canonical UUID v4", file=sys.stderr)
            return False
    return True

if stage in ("admission", "full") and not validate_owners():
    sys.exit(1)

ADMISSION_KINDS = {"ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"}

def load_base():
    rendered = subprocess.run(
        ["kubectl", "kustomize", str(base)],
        capture_output=True, text=True, check=True,
    )
    return [d for d in yaml.safe_load_all(rendered.stdout) if d]

def scoped_selector(selector):
    selector = selector or {}
    labels = dict(selector.get("matchLabels") or {})
    labels["lab.example/managed-by"] = "lab-runtime"
    selector["matchLabels"] = labels
    selector["matchExpressions"] = [{
        "key": "lab.example/owner-id",
        "operator": "In",
        "values": list(sorted(owners)),
    }]
    return selector

def scoped_admission(ca_b64):
    webhook = yaml.safe_load((base / "webhook.yaml").read_text())
    objects = []
    for hook in webhook["webhooks"]:
        hook["namespaceSelector"] = scoped_selector(hook.get("namespaceSelector"))
        hook.setdefault("clientConfig", {})["caBundle"] = ca_b64
    objects.append(webhook)
    for document in [d for d in yaml.safe_load_all((base / "policies/static-rules.yaml").read_text()) if d]:
        if document["kind"] == "ValidatingAdmissionPolicy":
            document["spec"]["matchConstraints"]["namespaceSelector"] = scoped_selector(
                document["spec"]["matchConstraints"].get("namespaceSelector"))
        objects.append(document)
    return objects

def serving_ca():
    """Validate the serving certificate and return (dir, ca_bundle_b64, crt).

    Checks the chain (CA signs the cert), that the private key matches the
    certificate, the exact SAN, and the validity window. Any mismatch is a
    refusal, and the caller deletes the apply target.
    """
    import base64
    import subprocess

    target = os.environ.get("TLS_DIR") or str(pathlib.Path(os.environ["OUT"]) / "tls")
    ca = pathlib.Path(target) / "ca.crt"
    crt = pathlib.Path(target) / "tls.crt"
    key = pathlib.Path(target) / "tls.key"
    if not (ca.exists() and crt.exists() and key.exists()):
        if os.environ.get("TLS_DIR"):
            print(f"refusing to render: {target} must contain ca.crt/tls.crt/tls.key", file=sys.stderr)
            return None, None, None
        result = subprocess.run(["sh", str(pathlib.Path(os.environ["BASE"]) / "certs/gen.sh"), target],
                                capture_output=True, text=True)
        if result.returncode != 0:
            print("refusing to render: could not generate serving TLS: " + result.stderr[-300:], file=sys.stderr)
            return None, None, None

    verify = subprocess.run(["openssl", "verify", "-CAfile", str(ca), str(crt)],
                            capture_output=True, text=True)
    if verify.returncode != 0:
        print("refusing to render: serving certificate is not signed by the supplied CA: " + verify.stderr.strip()[-200:],
              file=sys.stderr)
        return None, None, None
    cert_pub = subprocess.run(["openssl", "x509", "-in", str(crt), "-noout", "-pubkey"], capture_output=True, text=True)
    key_pub = subprocess.run(["openssl", "pkey", "-in", str(key), "-pubout"], capture_output=True, text=True)
    if cert_pub.returncode != 0 or key_pub.returncode != 0 or cert_pub.stdout.strip() != key_pub.stdout.strip():
        print("refusing to render: tls.key does not match tls.crt", file=sys.stderr)
        return None, None, None

    sans = subprocess.run(["openssl", "x509", "-in", str(crt), "-noout", "-ext", "subjectAltName"],
                          capture_output=True, text=True)
    dns = set()
    if sans.returncode == 0:
        for part in sans.stdout.replace("\n", ",").split(","):
            part = part.strip()
            if part.startswith("DNS:"):
                dns.add(part[4:].strip())
    allowed = {
        "lab-runtime",
        "lab-runtime.lab-runtime-system.svc",
        "lab-runtime.lab-runtime-system.svc.cluster.local",
    }
    if "lab-runtime.lab-runtime-system.svc" not in dns or dns - allowed:
        print("refusing to render: SAN must be exactly the runtime service names "
              f"(found {sorted(dns)}, extra {sorted(dns - allowed)})", file=sys.stderr)
        return None, None, None
    dates = subprocess.run(["openssl", "x509", "-in", str(crt), "-noout", "-checkend", "60"],
                           capture_output=True, text=True)
    if dates.returncode != 0:
        print("refusing to render: serving certificate is expired or expires within 60s", file=sys.stderr)
        return None, None, None
    return target, base64.b64encode(ca.read_bytes()).decode(), crt


def check_selector(selector, owners, name):
    problems = []
    selector = selector or {}
    labels = selector.get("matchLabels") or {}
    if labels.get("lab.example/managed-by") != "lab-runtime":
        problems.append(f"{name}: managed-by scope missing")
    expressions = selector.get("matchExpressions") or []
    if len(expressions) != 1:
        problems.append(f"{name}: expected exactly one matchExpression")
        return problems
    expression = expressions[0]
    if expression.get("key") != "lab.example/owner-id":
        problems.append(f"{name}: unexpected expression key {expression.get('key')!r}")
    if expression.get("operator") != "In":
        problems.append(f"{name}: operator must be In, not {expression.get('operator')!r}")
    if sorted(expression.get("values") or []) != sorted(owners):
        problems.append(f"{name}: owner set does not match the two verified UUIDs")
    return problems


base_objects = [d for d in load_base() if d["kind"] not in ADMISSION_KINDS]
admission_objects = []
if stage in ("admission", "full"):
    tls_path, ca_b64, crt = serving_ca()
    if ca_b64 is None:
        sys.exit(1)
    admission_objects = scoped_admission(ca_b64)

objects = base_objects if stage == "base" else admission_objects
if stage == "full":
    objects = base_objects + admission_objects

out.mkdir(parents=True, exist_ok=True)
target = out / ("pilot-bundle.yaml" if stage == "full" else f"pilot-{stage}.yaml")
with open(target, "w") as handle:
    yaml.safe_dump_all(objects, handle, sort_keys=False)

# Validate the file that was just written: the apply target itself, not a copy.
if stage in ("admission", "full"):
    sys.path.insert(0, str(base))
    import pilot_bundle_lib  # shared with validate-pilot-bundle.sh
    document = [d for d in yaml.safe_load_all(target.read_text()) if d]
    problems = pilot_bundle_lib.validate(document, stage, owners)
    if problems:
        target.unlink(missing_ok=True)
        for problem in problems:
            print("bundle invalid: " + problem, file=sys.stderr)
        sys.exit(1)

print(f"wrote {target} ({len(objects)} objects, stage={stage})")
PY
