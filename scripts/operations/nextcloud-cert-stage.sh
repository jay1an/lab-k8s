#!/bin/bash
# Run on lab-control-01. Issue only, without installing or reloading Caddy.
set -eu
sudo /bin/bash -s <<'ROOT'
set -eu
umask 077
domain=cloud.lab.apple1ab.site
home=/root/.acme.sh
bundle="$home/${domain}_ecc"
test "$(hostname -s)" = lab-control-01 || { echo "Wrong host"; exit 1; }
for f in "$home/acme.sh" /etc/lab-net/dnspod.env; do
    test -r "$f" || { echo "Missing $f"; exit 1; }
done
if ! test -s "$bundle/fullchain.cer"; then
    log=$(mktemp /root/nextcloud-issue.XXXXXXXX)
    echo 'Requesting cloud certificate via DNSPod. Waiting for DNS validation; do not re-run.'
    if ! (
        set -a
        . /etc/lab-net/dnspod.env
        set +a
        test -n "${DP_Id:-}" && test -n "${DP_Key:-}" || exit 1
        exec "$home/acme.sh" --home "$home" --issue --dns dns_dp \
            -d "$domain" --keylength ec-384 --server letsencrypt
    ) >"$log" 2>&1; then
        echo "Issue failed. Inspect $log locally. Do not share the raw log."
        exit 1
    fi
fi
cd "$bundle"
test "$(openssl x509 -in "$domain.cer" -noout -ext subjectAltName | tail -n +2 | xargs)" = "DNS:$domain"
openssl verify -purpose sslserver -verify_hostname "$domain" -untrusted ca.cer "$domain.cer"
openssl x509 -in fullchain.cer -noout -checkend 604800 -dates -issuer -ext subjectAltName
certpub=$(openssl x509 -in fullchain.cer -noout -pubkey)
keypub=$(openssl pkey -in "$domain.key" -pubout)
test "$certpub" = "$keypub"
test "$(openssl x509 -in fullchain.cer -noout -fingerprint -sha256)" = "$(openssl x509 -in "$domain.cer" -noout -fingerprint -sha256)"
echo "Cloud certificate staged only. Caddy unchanged."
ROOT
