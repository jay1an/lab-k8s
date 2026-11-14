#!/bin/sh
# Render the isolated official Coder candidate and refuse incomplete input.
#
#   sh render.sh --inputs /path/to/candidate.env            # print manifests
#   sh render.sh --inputs /path/to/candidate.env --out FILE
#   sh render.sh --check-inputs --inputs /path/to/candidate.env
#
# This script never applies anything: there is no --apply, and it does not
# contact the cluster. Secrets are referenced by name only; the operator creates
# them during joint acceptance.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
inputs=""
out=""
mode="render"

while [ $# -gt 0 ]; do
  case "$1" in
    --inputs) [ $# -ge 2 ] || { echo "--inputs needs a file" >&2; exit 2; }; inputs=$2; shift 2 ;;
    --out)    [ $# -ge 2 ] || { echo "--out needs a file" >&2; exit 2; }; out=$2; shift 2 ;;
    --check-inputs) mode="check"; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

[ -n "$inputs" ] || { echo "provide --inputs (see inputs.example.env)" >&2; exit 2; }
[ -f "$inputs" ] || { echo "inputs file not found: $inputs" >&2; exit 2; }

# shellcheck disable=SC1090
. "$inputs"

fail=0
require() {
  eval "value=\${$1:-}"
  if [ -z "$value" ]; then
    echo "missing input: $1" >&2
    fail=1
    return
  fi
  case "$value" in
    *REPLACE*|*replace*|*CHANGEME*|*changeme*|*example.invalid*|*fake*|*TODO*|*:latest)
      echo "input $1 still looks like a placeholder: $value" >&2
      fail=1
      ;;
  esac
}

require CODER_IMAGE
require CODER_ACCESS_URL
require CODER_WILDCARD_ACCESS_URL
require RUNTIME_PACK_CLAIM
require DATABASE_NAMESPACE
require DATABASE_SELECTOR
require POLICY_NAMESPACE
require POLICY_SELECTOR
require API_SERVER_CIDR

# Image must be digest-pinned: a tag can be replaced under us.
case "${CODER_IMAGE:-}" in
  *@sha256:*) : ;;
  *) echo "CODER_IMAGE must be pinned by digest (@sha256:...)" >&2; fail=1 ;;
esac

# Access URL: https origin only (no path, query or fragment).
case "${CODER_ACCESS_URL:-}" in
  https://?*) : ;;
  *) echo "CODER_ACCESS_URL must be an https URL" >&2; fail=1 ;;
esac
case "${CODER_ACCESS_URL:-}" in
  *\?*|*\#*) echo "CODER_ACCESS_URL must not carry a query or fragment" >&2; fail=1 ;;
esac
access_rest=${CODER_ACCESS_URL#https://}
case "$access_rest" in
  */*) echo "CODER_ACCESS_URL must be an origin without a path" >&2; fail=1 ;;
  "") echo "CODER_ACCESS_URL must include a host" >&2; fail=1 ;;
esac

case "${CODER_WILDCARD_ACCESS_URL:-}" in
  https://\*.*) : ;;
  *) echo "CODER_WILDCARD_ACCESS_URL must be https://*.<host>" >&2; fail=1 ;;
esac

[ "$fail" -eq 0 ] || { echo "candidate inputs are not ready; refusing to render" >&2; exit 1; }

if [ "$mode" = "check" ]; then
  echo "candidate inputs are complete and digest-pinned"
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$here"/* "$work"/

# Substitute placeholders in the copied tree only.
for file in "$work"/configmap.yaml "$work"/deployment.yaml "$work"/networkpolicy.yaml; do
  [ -f "$file" ] || continue
  sed -i \
    -e "s|__CODER_IMAGE__|$CODER_IMAGE|g" \
    -e "s|__CODER_ACCESS_URL__|$CODER_ACCESS_URL|g" \
    -e "s|__CODER_WILDCARD_ACCESS_URL__|$CODER_WILDCARD_ACCESS_URL|g" \
    -e "s|__RUNTIME_PACK_CLAIM__|$RUNTIME_PACK_CLAIM|g" \
    -e "s|__DATABASE_NAMESPACE__|$DATABASE_NAMESPACE|g" \
    -e "s|__DATABASE_SELECTOR__|$DATABASE_SELECTOR|g" \
    -e "s|__POLICY_NAMESPACE__|$POLICY_NAMESPACE|g" \
    -e "s|__POLICY_SELECTOR__|$POLICY_SELECTOR|g" \
    -e "s|__API_SERVER_CIDR__|$API_SERVER_CIDR|g" \
    "$file"
done

# Any remaining placeholder is a bug in this script or an unmapped input.
if grep -R "__[A-Z_]*__" "$work"/*.yaml >/dev/null 2>&1; then
  echo "unresolved placeholder remains after rendering:" >&2
  grep -Ro "__[A-Z_]*__" "$work"/*.yaml | sort -u >&2
  exit 1
fi

rendered=$(kubectl kustomize "$work")

if [ -n "$out" ]; then
  printf '%s\n' "$rendered" >"$out"
  echo "rendered $(printf '%s\n' "$rendered" | grep -c '^kind:') objects to $out"
else
  printf '%s\n' "$rendered"
fi
