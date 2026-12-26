<?php
declare(strict_types=1);

use OCA\LabExchangeDav\Scope\ProjectCredential;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\ICertificateManager;
use OCP\Server;

require 'lib/base.php';
\OC_App::loadApps();
$targets = json_decode(stream_get_contents(STDIN), true, 4, JSON_THROW_ON_ERROR);
if (!is_array($targets) || count($targets) > 8) {
    exit(10);
}

$scopes = Server::get(ScopeStore::class)->all();
$bundle = Server::get(ICertificateManager::class)->getAbsoluteBundlePath();
$results = [];
foreach ($targets as [$host, $projectsOnly]) {
    if (!is_bool($projectsOnly) || !is_string($host) ||
        !preg_match('/^exchange-dav-[a-f0-9]{32}\.coder-u-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\.svc$/D', $host)) {
        exit(11);
    }
    $found = array_values(array_filter($scopes, static fn ($scope) => ($scope['dns'] ?? '') === $host));
    if (count($found) !== 1) {
        $results[] = null;
        continue;
    }
    $curl = curl_init('https://' . $host . ':8443/');
    curl_setopt_array($curl, [
        CURLOPT_CONNECT_ONLY => true, CURLOPT_TIMEOUT => 4, CURLOPT_PROXY => '', CURLOPT_FOLLOWLOCATION => false,
        CURLOPT_SSL_VERIFYHOST => 2, CURLOPT_SSL_VERIFYPEER => true, CURLOPT_CERTINFO => true,
        CURLOPT_RETURNTRANSFER => true,
    ]);
    if ($projectsOnly) {
        $credential = Server::get(ProjectCredential::class)->read($found[0]);
        if ($credential === null) {
            $results[] = null;
            continue;
        }
        curl_setopt($curl, CURLOPT_CAINFO_BLOB, $credential['ca']);
        unset($credential);
    } else {
        curl_setopt($curl, CURLOPT_CAINFO, $bundle);
    }
    $ok = curl_exec($curl) !== false && curl_errno($curl) === 0;
    $leaf = curl_getinfo($curl, CURLINFO_CERTINFO)[0]['Cert'] ?? '';
    $results[] = $ok && $leaf !== '' ? openssl_x509_fingerprint($leaf, 'sha256') : null;
    unset($curl);
}
echo json_encode($results, JSON_THROW_ON_ERROR);
