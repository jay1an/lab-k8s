#!/bin/sh
# Render the isolated official Coder candidate. Fails closed on incomplete or
# suspicious input and NEVER applies anything.
#
#   sh render.sh --check-inputs --inputs FILE
#   sh render.sh --inputs FILE [--out FILE] [--smoke]
#
# The inputs file is parsed as data only: it is not sourced, and unknown keys are
# rejected. `--smoke` exists solely so a synthetic digest can render for layout
# review; it prints a warning and must never be used for a candidate.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
inputs=""
out=""
mode="render"
smoke=0

while [ $# -gt 0 ]; do
  case "$1" in
    --inputs) [ $# -ge 2 ] || { echo "--inputs needs a file" >&2; exit 2; }; inputs=$2; shift 2 ;;
    --out) [ $# -ge 2 ] || { echo "--out needs a file" >&2; exit 2; }; out=$2; shift 2 ;;
    --check-inputs) mode="check"; shift ;;
    --smoke) smoke=1; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -n "$inputs" ] || { echo "provide --inputs (see inputs.example.env)" >&2; exit 2; }
[ -f "$inputs" ] || { echo "inputs file not found: $inputs" >&2; exit 2; }

ALLOWED_KEYS="CODER_IMAGE CODER_IMAGE_PROVENANCE CODER_ACCESS_URL CODER_WILDCARD_HOSTNAME LAB_POLICY_INTERNAL_URL RUNTIME_PACK_CLAIM DATABASE_NAMESPACE DATABASE_SELECTOR POLICY_NAMESPACE POLICY_SELECTOR API_SERVER_CIDR OIDC_PATCH"

repo=$(CDPATH= cd -- "$here/../.." && pwd)
DEFAULT_OIDC_PATCH="$repo/deploy/candidate-config/identity/coder-oidc-only.patch.yaml"

# The digest is only accepted with the recorded provenance of the official
# source it came from; a 64-character string alone proves nothing.
OFFICIAL_SOURCE_SHA256="5f21f1f135757dc2e9fce89cc210819fe04db395ad00dcbd60b7fcaf05891859"

# value_of prints the last assignment for a key without executing the file.
value_of() {
  awk -v key="$1" '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*$/ { next }
    {
      pos = index($0, "=")
      if (pos == 0) { next }
      k = substr($0, 1, pos - 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", k)
      if (k != key) { next }
      v = substr($0, pos + 1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", v)
      if (v ~ /^".*"$/) { v = substr(v, 2, length(v) - 2) }
      last = v
    }
    END { if (last != "") print last }
  ' "$inputs"
}

# Reject unknown keys: a typo must not silently fall back to a default.
while IFS= read -r line; do
  case "$line" in
    ""|\#*) continue ;;
  esac
  key=${line%%=*}
  case "$line" in
    *=*) : ;;
    *) echo "malformed input line (no '='): $line" >&2; exit 1 ;;
  esac
  key=$(printf '%s' "$key" | tr -d '[:space:]')
  found=0
  for allowed in $ALLOWED_KEYS; do
    [ "$key" = "$allowed" ] && found=1
  done
  [ "$found" -eq 1 ] || { echo "unknown input key: $key" >&2; exit 1; }
done <"$inputs"

# The same key twice with different values is ambiguous: reject it.
if awk -F'=' '
  /^[[:space:]]*#/ { next }
  /^[[:space:]]*$/ { next }
  {
    key = $1
    value = substr($0, index($0, "=") + 1)
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", key)
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", value)
    if (key in seen && seen[key] != value) { exit 3 }
    seen[key] = value
  }
' "$inputs"; then :; else
  echo "conflicting duplicate input key" >&2
  exit 1
fi

fail=0

CODER_IMAGE=$(value_of CODER_IMAGE)
CODER_IMAGE_PROVENANCE=$(value_of CODER_IMAGE_PROVENANCE)
OIDC_PATCH=$(value_of OIDC_PATCH)
CODER_ACCESS_URL=$(value_of CODER_ACCESS_URL)
CODER_WILDCARD_HOSTNAME=$(value_of CODER_WILDCARD_HOSTNAME)
LAB_POLICY_INTERNAL_URL=$(value_of LAB_POLICY_INTERNAL_URL)
RUNTIME_PACK_CLAIM=$(value_of RUNTIME_PACK_CLAIM)
DATABASE_NAMESPACE=$(value_of DATABASE_NAMESPACE)
DATABASE_SELECTOR=$(value_of DATABASE_SELECTOR)
POLICY_NAMESPACE=$(value_of POLICY_NAMESPACE)
POLICY_SELECTOR=$(value_of POLICY_SELECTOR)
API_SERVER_CIDR=$(value_of API_SERVER_CIDR)

need() {
  value=$1
  name=$2
  if [ -z "$value" ]; then
    echo "missing input: $name" >&2
    fail=1
    return
  fi
  case "$value" in
    *REPLACE*|*replace*|*CHANGEME*|*changeme*|*example.invalid*|*fake*|*TODO*|*:latest)
      echo "input $name still looks like a placeholder: $value" >&2
      fail=1
      ;;
  esac
}

need "$CODER_IMAGE" CODER_IMAGE
need "$CODER_IMAGE_PROVENANCE" CODER_IMAGE_PROVENANCE
OIDC_PATCH=${OIDC_PATCH:-$DEFAULT_OIDC_PATCH}
[ -f "$OIDC_PATCH" ] || { echo "OIDC patch not found: $OIDC_PATCH (W2 owns this file)" >&2; fail=1; }
need "$CODER_ACCESS_URL" CODER_ACCESS_URL
need "$CODER_WILDCARD_HOSTNAME" CODER_WILDCARD_HOSTNAME
need "$LAB_POLICY_INTERNAL_URL" LAB_POLICY_INTERNAL_URL
need "$RUNTIME_PACK_CLAIM" RUNTIME_PACK_CLAIM
need "$DATABASE_NAMESPACE" DATABASE_NAMESPACE
need "$DATABASE_SELECTOR" DATABASE_SELECTOR
need "$POLICY_NAMESPACE" POLICY_NAMESPACE
need "$POLICY_SELECTOR" POLICY_SELECTOR
need "$API_SERVER_CIDR" API_SERVER_CIDR

# --- image digest -------------------------------------------------------
digest=""
case "$CODER_IMAGE" in
  *@sha256:*) digest=${CODER_IMAGE##*@sha256:} ;;
  *) echo "CODER_IMAGE must be pinned by digest (@sha256:<64 hex>)" >&2; fail=1 ;;
esac
if [ -n "$digest" ]; then
  case "$digest" in
    *[!0-9a-f]*) echo "digest must be 64 lowercase hex characters" >&2; fail=1 ;;
  esac
  if [ "${#digest}" -ne 64 ]; then
    echo "digest must be exactly 64 hex characters" >&2
    fail=1
  fi
  # A repeated single character is the classic fake digest (111..., abc...).
  unique=$(printf '%s' "$digest" | fold -w1 | sort -u | wc -l)
  if [ "$unique" -le 1 ]; then
    if [ "$smoke" -eq 1 ]; then
      echo "warning: smoke mode with a synthetic digest; NOT deployable" >&2
    else
      echo "digest looks synthetic (single repeated character); use --smoke only for layout review" >&2
      fail=1
    fi
  fi
fi

# --- provenance ---------------------------------------------------------
prov_sha=""
case "$CODER_IMAGE_PROVENANCE" in
  source-sha256:*) prov_sha=${CODER_IMAGE_PROVENANCE#source-sha256:} ;;
  *) echo "CODER_IMAGE_PROVENANCE must be source-sha256:<64 hex>" >&2; fail=1 ;;
esac
if [ -n "$prov_sha" ]; then
  case "$prov_sha" in
    *[!0-9a-f]*) echo "provenance hash must be lowercase hex" >&2; fail=1 ;;
  esac
  if [ "${#prov_sha}" -ne 64 ]; then
    echo "provenance hash must be 64 hex characters" >&2
    fail=1
  fi
  if [ "$smoke" -eq 0 ] && [ "$prov_sha" != "$OFFICIAL_SOURCE_SHA256" ]; then
    echo "digest provenance does not match the recorded official v2.38.7 source" >&2
    fail=1
  fi
fi

# --- public origin ------------------------------------------------------
case "$CODER_ACCESS_URL" in
  https://?*) : ;;
  *) echo "CODER_ACCESS_URL must be https" >&2; fail=1 ;;
esac
case "$CODER_ACCESS_URL" in
  *\?*|*\#*) echo "CODER_ACCESS_URL must not carry a query or fragment" >&2; fail=1 ;;
  *@*) echo "CODER_ACCESS_URL must not carry userinfo" >&2; fail=1 ;;
esac
origin_rest=${CODER_ACCESS_URL#https://}
case "$origin_rest" in
  */*) echo "CODER_ACCESS_URL must be an origin without a path" >&2; fail=1 ;;
  "") echo "CODER_ACCESS_URL must include a host" >&2; fail=1 ;;
  *:443) echo "omit the default :443 from CODER_ACCESS_URL" >&2; fail=1 ;;
esac

# --- wildcard hostname (never a URL) ------------------------------------
case "$CODER_WILDCARD_HOSTNAME" in
  *://*) echo "CODER_WILDCARD_HOSTNAME must not contain a scheme" >&2; fail=1 ;;
  \*.*) : ;;
  *) echo "CODER_WILDCARD_HOSTNAME must look like *.apps.<host>" >&2; fail=1 ;;
esac
case "$CODER_WILDCARD_HOSTNAME" in
  */*|*:*|*@*) echo "CODER_WILDCARD_HOSTNAME must be a hostname only" >&2; fail=1 ;;
esac
printf '%s\n' "$CODER_WILDCARD_HOSTNAME" | sed 's/^\*\.//' | grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$' \
  || { echo "CODER_WILDCARD_HOSTNAME is not a valid DNS hostname" >&2; fail=1; }

# --- internal policy URL ------------------------------------------------
case "$LAB_POLICY_INTERNAL_URL" in
  http://?*) : ;;
  *) echo "LAB_POLICY_INTERNAL_URL must be an http URL" >&2; fail=1 ;;
esac
case "$LAB_POLICY_INTERNAL_URL" in
  *@*) echo "LAB_POLICY_INTERNAL_URL must not carry userinfo" >&2; fail=1 ;;
esac
policy_rest=${LAB_POLICY_INTERNAL_URL#http://}
case "$policy_rest" in
  */*) echo "LAB_POLICY_INTERNAL_URL must not carry a path" >&2; fail=1 ;;
  "") echo "LAB_POLICY_INTERNAL_URL must include a host and port" >&2; fail=1 ;;
  *:8100) : ;;
  *) echo "LAB_POLICY_INTERNAL_URL must target the internal :8100 listener exactly" >&2; fail=1 ;;
esac

# --- names, selectors, CIDR --------------------------------------------
for pair in "RUNTIME_PACK_CLAIM:$RUNTIME_PACK_CLAIM" "DATABASE_NAMESPACE:$DATABASE_NAMESPACE" \
            "DATABASE_SELECTOR:$DATABASE_SELECTOR" "POLICY_NAMESPACE:$POLICY_NAMESPACE" \
            "POLICY_SELECTOR:$POLICY_SELECTOR"; do
  name=${pair%%:*}
  value=${pair#*:}
  printf '%s' "$value" | grep -Eq '^[a-z0-9]([a-z0-9-]*[a-z0-9])?$' \
    || { echo "$name is not a valid DNS label: $value" >&2; fail=1; }
  [ "${#value}" -le 63 ] || { echo "$name is too long" >&2; fail=1; }
done
printf '%s\n' "$API_SERVER_CIDR" | awk -F'[./]' '
  NF != 5 { exit 1 }
  {
    for (i = 1; i <= 4; i++) {
      if ($i !~ /^(0|[1-9][0-9]{0,2})$/) exit 1
      if ($i + 0 > 255) exit 1
    }
    if ($5 !~ /^(0|[1-9][0-9]?)$/) exit 1
    if ($5 + 0 > 32) exit 1
  }
' || { echo "API_SERVER_CIDR must be a valid IPv4 address with prefix 0-32" >&2; fail=1; }

[ "$fail" -eq 0 ] || { echo "candidate inputs are not ready; refusing to render" >&2; exit 1; }

if [ "$mode" = "check" ]; then
  cat >&2 <<'NOTE'
candidate config is complete and structurally valid.

Still unresolved for a real deployment (operator/W1/W2 inputs):
  * the official image must be imported into the node cache and the digest
    re-verified against the pull (a valid digest string is not proof of import);
  * TLS for coder-candidate.lab.internal and its app wildcard is issued and
    routed by the host gateway, not by this package;
  * the runtime-pack PVC must exist, be Bound in lab-coder-official and carry
    executable terraform/helper plus a provider mirror at the terraformrc path;
  * the Secret coder-secrets must provide postgres-url and
    policy-provisioner-token; the candidate database must be restored/verified
    before any old account is started.
NOTE
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$here"/* "$work"/

for file in "$work"/configmap.yaml "$work"/deployment.yaml; do
  sed -i \
    -e "s|__CODER_IMAGE__|$CODER_IMAGE|g" \
    -e "s|__CODER_ACCESS_URL__|$CODER_ACCESS_URL|g" \
    -e "s|__CODER_WILDCARD_HOSTNAME__|$CODER_WILDCARD_HOSTNAME|g" \
    -e "s|__LAB_POLICY_INTERNAL_URL__|$LAB_POLICY_INTERNAL_URL|g" \
    -e "s|__RUNTIME_PACK_CLAIM__|$RUNTIME_PACK_CLAIM|g" \
    "$file"
done
for file in "$work"/networkpolicy.yaml; do
  sed -i \
    -e "s|__DATABASE_NAMESPACE__|$DATABASE_NAMESPACE|g" \
    -e "s|__DATABASE_SELECTOR__|$DATABASE_SELECTOR|g" \
    -e "s|__POLICY_NAMESPACE__|$POLICY_NAMESPACE|g" \
    -e "s|__POLICY_SELECTOR__|$POLICY_SELECTOR|g" \
    -e "s|__API_SERVER_CIDR__|$API_SERVER_CIDR|g" \
    "$file"
done

if grep -R "__[A-Z_]*__" "$work"/*.yaml >/dev/null 2>&1; then
  echo "unresolved placeholder remains after rendering:" >&2
  grep -Ro "__[A-Z_]*__" "$work"/*.yaml | sort -u >&2
  exit 1
fi

if [ "$smoke" -eq 1 ]; then
  echo "SMOKE RENDER ONLY: not deployable" >&2
fi

rendered=$(kubectl kustomize "$work")

# Merge W2's OIDC-only patch: same args/env as the IdP side, not an equivalent
# hand-written copy. The patch must agree with our access URL and issuer.
if [ -f "$OIDC_PATCH" ]; then
  rendered=$(printf '%s' "$rendered" | OIDC_PATCH="$OIDC_PATCH" ACCESS_URL="$CODER_ACCESS_URL" python3 -c '
import os, sys, yaml
docs = [d for d in yaml.safe_load_all(sys.stdin.read()) if d]
patch = yaml.safe_load(open(os.environ["OIDC_PATCH"]))
container_patch = patch["spec"]["template"]["spec"]["containers"][0]
patch_args = container_patch.get("args", [])
patch_env = {e["name"]: e for e in container_patch.get("env", [])}
need = {
    "--oidc-allow-signups=false": False,
    "--oidc-scopes=openid,profile,email": False,
    "--oidc-issuer-url=" + "https://idp-candidate.lab.internal/realms/lab-candidate": False,
    "--access-url=" + os.environ["ACCESS_URL"]: False,
    "--disable-password-auth": False,
}
for arg in patch_args:
    if arg in need:
        need[arg] = True
missing = [k for k, seen in need.items() if not seen]
if missing:
    print("OIDC patch is missing required settings: " + ", ".join(missing), file=sys.stderr)
    sys.exit(1)
for doc in docs:
    if doc.get("kind") != "Deployment" or doc["metadata"]["name"] != "coder":
        continue
    container = doc["spec"]["template"]["spec"]["containers"][0]
    args = container.setdefault("args", [])
    flags = {a.split("=", 1)[0]: i for i, a in enumerate(args)}
    for arg in patch_args:
        flag = arg.split("=", 1)[0]
        if flag in flags:
            args[flags[flag]] = arg
        else:
            args.append(arg)
    env = container.setdefault("env", [])
    index = {e["name"]: i for i, e in enumerate(env)}
    for name, item in patch_env.items():
        if name in index:
            env[index[name]] = item
        else:
            env.append(item)
print(yaml.safe_dump_all(docs, sort_keys=False))
')
fi
if [ -n "$out" ]; then
  printf '%s\n' "$rendered" >"$out"
  echo "rendered $(printf '%s\n' "$rendered" | grep -c '^kind:') objects to $out" >&2
else
  printf '%s\n' "$rendered"
fi
