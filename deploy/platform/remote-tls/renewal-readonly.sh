#!/bin/sh
# Root read-only renewal inventory; never prints key material or secrets.
set -eu
CERT=/etc/lab-portal/certs/lab-apple1ab-fullchain.pem
CURRENT=/etc/lab-portal
echo "== date/host =="; date -Is; hostname
echo "== cert =="
if [ -r "$CERT" ]; then openssl x509 -in "$CERT" -noout -subject -issuer -enddate -ext subjectAltName; else echo "cert unreadable: $CERT"; fi
echo "== active release =="; readlink -f "$CURRENT" 2>/dev/null || true
echo "== renewal timers/services =="
systemctl list-timers --all --no-pager 2>/dev/null | grep -Ei 'acme|certbot|renew|portal|caddy' || true
systemctl list-units --all --no-pager 2>/dev/null | grep -Ei 'acme|certbot|renew|portal|caddy' || true
echo "== cron =="
printf '%s\n' 'Matching entries in current crontab (count only):'
crontab -l 2>/dev/null | grep -Eic 'acme|certbot|renew|caddy|portal' || true
find /etc/cron.d /etc/cron.daily -maxdepth 1 -type f 2>/dev/null | grep -Ei 'acme|certbot|renew' || true
echo "== config/renewal locations =="
for d in /etc/letsencrypt /etc/acme.sh /root/.acme.sh /var/lib/acme /var/lib/caddy; do [ -e "$d" ] && ls -ld "$d"; done
echo "== caddy cert load lines (paths only) =="
python3 - "$CURRENT/caddy.json" <<'PY'
import json,sys
try:
    c=json.load(open(sys.argv[1]))
    for e in c.get("apps",{}).get("tls",{}).get("certificates",{}).get("load_files",[]):
        print(e.get("certificate"), e.get("key"))
except Exception as e:
    print("caddy config unreadable:", type(e).__name__)
PY
