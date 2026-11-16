#!/bin/sh
# Build the lab-runtime-webhook-tls Secret from locally generated certs.
#
#   certs/gen.sh out
#   certs/secret.sh out > out/tls-secret.yaml
#
# Pure local transformation. The Secret must be applied BEFORE the runtime
# Deployment: the Deployment mounts it, so a missing Secret leaves the pod
# unstartable and the fail-closed webhook has no backend.
set -eu

dir=${1:-out}
[ -f "$dir/tls.crt" ] || { echo "missing $dir/tls.crt; run certs/gen.sh first" >&2; exit 1; }
[ -f "$dir/tls.key" ] || { echo "missing $dir/tls.key; run certs/gen.sh first" >&2; exit 1; }

b64() {
  if base64 --help 2>/dev/null | grep -q -- '-w'; then
    base64 -w0 "$1"
  else
    base64 <"$1" | tr -d '\n'
  fi
}

cat <<YAML
apiVersion: v1
kind: Secret
metadata:
  name: lab-runtime-webhook-tls
  namespace: lab-runtime-system
  labels:
    lab.example/managed-by: lab-runtime
type: kubernetes.io/tls
data:
  tls.crt: $(b64 "$dir/tls.crt")
  tls.key: $(b64 "$dir/tls.key")
YAML
