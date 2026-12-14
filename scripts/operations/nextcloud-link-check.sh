#!/bin/bash
# No issuance, gateway reloads, or container writes. No raw ACME log output.
set -eu
sudo /bin/bash -s <<'ROOT'
set -eu
domain=cloud.lab.apple1ab.site
bundle="/root/.acme.sh/${domain}_ecc"
if test -s "$bundle/fullchain.cer"; then
    openssl x509 -in "$bundle/fullchain.cer" -noout -dates -ext subjectAltName
    openssl verify -purpose sslserver -verify_hostname "$domain" -untrusted "$bundle/ca.cer" "$bundle/$domain.cer" || echo "chain check failed"
else
    echo 'No staged fullchain'
fi
python3 - <<'PY'
from pathlib import Path
logs = [p for p in Path('/root').glob('nextcloud-issue.*') if p.is_file()]
if logs:
    log = max(logs, key=lambda p: p.stat().st_mtime)
    stages = ['adding txt','adding record','txt record has been successfully added',
              'checking dns','not valid yet','all checks succeeded','verifying:',
              'pending','removing dns','removed','success','cert success','error',
              'invalid','timeout','too many','rate limit','unauthorized','failed']
    events = []
    for line in log.read_text(errors='replace').lower().splitlines():
        event = next((s for s in stages if s in line), None)
        if event and (not events or events[-1] != event):
            events.append(event)
    print('ACME events', events[-12:])
PY
ROOT

echo 'Compose and DNS settings'
sudo docker inspect -f 'project={{index .Config.Labels "com.docker.compose.project"}} service={{index .Config.Labels "com.docker.compose.service"}} config={{index .Config.Labels "com.docker.compose.project.config_files"}} DNS={{json .HostConfig.Dns}}' ra-app
sudo docker exec ra-app cat /etc/resolv.conf | awk '$1=="nameserver"{print $1,$2}'
sudo docker exec -u 99 ra-app php /var/www/html/occ config:system:get trusted_proxies || echo 'trusted_proxies unset or unavailable'
sudo docker exec ra-web nginx -T | awk '$1=="proxy_set_header" && tolower($2) ~ /^(host|x-forwarded-proto|x-forwarded-host|x-forwarded-for)$/ {print $1,$2,($3 ~ /^[$a-zA-Z0-9_.-]+;$/ ? $3 : "[custom]")}'
echo 'Checking Keycloak from ra-app with normal DNS and with the gateway IP'
sudo docker exec -i -u 99 ra-app php <<'PHP'
<?php
$host = 'idp.lab.apple1ab.site';
$issuer = "https://$host/realms/lab-candidate";
if (!function_exists('curl_init')) {echo "PHP curl unavailable\n";exit(1);}
foreach (['normal','pinned'] as $mode) {
    $c = curl_init("$issuer/.well-known/openid-configuration");
    curl_setopt_array($c, [CURLOPT_RETURNTRANSFER=>true, CURLOPT_TIMEOUT=>10,
        CURLOPT_FOLLOWLOCATION=>false, CURLOPT_PROXY=>'', CURLOPT_SSL_VERIFYHOST=>2,
        CURLOPT_SSL_VERIFYPEER=>true]);
    if ($mode === 'pinned') curl_setopt($c, CURLOPT_RESOLVE, ["$host:443:192.168.1.205"]);
    $data = curl_exec($c);
    $ok = $data !== false && (json_decode($data, true)['issuer'] ?? '') === $issuer;
    printf("%s curl=%d HTTP=%d issuer=%s\n",$mode,curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE),$ok?'OK':'failed');
}
PHP
