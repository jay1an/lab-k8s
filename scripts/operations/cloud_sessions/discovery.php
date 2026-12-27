<?php

// Exercise effective Nextcloud config in a fresh process, also on a negative
// control. Only the booleans and the verified response status leave this pod.
if (PHP_SAPI !== 'cli' || getcwd() !== '/var/www/html' || posix_geteuid() !== 99) {
    exit(1);
}
$_SERVER['SCRIPT_FILENAME'] = getcwd() . '/occ';
$_SERVER['SCRIPT_NAME'] = '/occ';
$_SERVER['HTTP_HOST'] = $argv[1];
$_SERVER['REQUEST_METHOD'] = $argv[2];
$_SERVER['REQUEST_URI'] = $argv[3];
define('OC_CONSOLE', true);
require 'lib/base.php';
$config = \OCP\Server::get(\OCP\IConfig::class);
$domains = $config->getSystemValue('trusted_domains', []);
$excluded = $config->getSystemValue('proxyexclude', []);
$result = [
    'direct' => is_array($excluded) && ($excluded['lab-logout'] ?? '') === 'idp.lab.apple1ab.site',
    'local' => $config->getSystemValueBool('allow_local_remote_servers', false),
    'private' => in_array($argv[1], $domains, true),
    'public' => in_array('cloud.lab.apple1ab.site', $domains, true),
];
if ($argv[4] !== '' && $result['direct'] && $result['local'] && $result['private']) {
    try {
        $issuer = $argv[4];
        $client = \OCP\Server::get(\OCP\Http\Client\IClientService::class)->newClient();
        $response = $client->get($issuer . '/.well-known/openid-configuration', [
            'timeout' => 8,
            'allow_redirects' => false,
        ]);
        $result['status'] = $response->getStatusCode();
        $result['issuer'] = (json_decode($response->getBody(), true)['issuer'] ?? '') === $issuer;
    } catch (Throwable $error) {
        $result['status'] = 0;
    }
}
echo json_encode($result);
