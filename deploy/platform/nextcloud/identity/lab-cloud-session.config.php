<?php

// The private service hostname is accepted exclusively for Keycloak's signed
// notification. The regular gateway and every interactive route stay unchanged.
$CONFIG = [];
if (($_SERVER['HTTP_HOST'] ?? '') === 'cloud.lab-cloud.svc.cluster.local'
    && ($_SERVER['REQUEST_METHOD'] ?? '') === 'POST'
    && ($_SERVER['REQUEST_URI'] ?? '') === '/index.php/apps/user_oidc/backchannel-logout/nextcloud') {
    // Nextcloud recursively merges settings by key. An unnamed index 0
    // would replace localhost and collide with the separate DAV exclusions.
    $CONFIG = [
        'trusted_domains' => ['lab-logout' => 'cloud.lab-cloud.svc.cluster.local'],
        'allow_local_remote_servers' => true,
        'proxyexclude' => ['lab-logout' => 'idp.lab.apple1ab.site'],
    ];
}
