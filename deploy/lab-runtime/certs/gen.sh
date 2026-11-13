#!/bin/sh
# Generate a local CA and webhook serving certificate.
#
# Runs as an ordinary user, writes only into the output directory and never
# contacts the cluster. Installing the resulting Secret is a cluster-admin
# step deferred to joint acceptance; see README.md.
set -eu

out=${1:-out}
umask 077
mkdir -p "$out"

if [ -f "$out/ca.crt" ]; then
  echo "refusing to overwrite existing CA in $out" >&2
  exit 1
fi

openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
  -subj "/CN=lab-runtime-webhook-ca" \
  -addext "basicConstraints=critical,CA:TRUE" \
  -keyout "$out/ca.key" -out "$out/ca.crt" 2>/dev/null

cat >"$out/server.ext" <<'EOF'
subjectAltName=DNS:lab-runtime,DNS:lab-runtime.lab-runtime-system.svc,DNS:lab-runtime.lab-runtime-system.svc.cluster.local
extendedKeyUsage=serverAuth
EOF

openssl req -new -newkey rsa:2048 -nodes \
  -subj "/CN=lab-runtime.lab-runtime-system.svc" \
  -keyout "$out/tls.key" -out "$out/server.csr" 2>/dev/null

openssl x509 -req -in "$out/server.csr" \
  -CA "$out/ca.crt" -CAkey "$out/ca.key" -CAcreateserial \
  -days 825 -extfile "$out/server.ext" -out "$out/tls.crt" 2>/dev/null

openssl verify -CAfile "$out/ca.crt" "$out/tls.crt"
echo "certificates written to $out"
