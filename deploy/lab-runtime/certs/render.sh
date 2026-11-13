#!/bin/sh
# Render the webhook manifest with the generated CA bundle.
#
#   certs/gen.sh out
#   certs/render.sh out > out/webhook.yaml
#
# Pure local transformation: no cluster access.
set -eu

dir=${1:-out}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
template="$here/../webhook.yaml"

[ -f "$dir/ca.crt" ] || { echo "missing $dir/ca.crt; run gen.sh first" >&2; exit 1; }

if command -v base64 >/dev/null 2>&1; then
  if base64 --help 2>/dev/null | grep -q -- '-w'; then
    ca=$(base64 -w0 "$dir/ca.crt")
  else
    ca=$(base64 <"$dir/ca.crt" | tr -d '\n')
  fi
else
  echo "base64 is required" >&2
  exit 1
fi

# Replace only the empty caBundle values, leaving the comment block intact.
awk -v ca="$ca" '{ if ($0 == "      caBundle: \"\"") { print "      caBundle: \"" ca "\"" } else { print } }' "$template"
