<?php
declare(strict_types=1);

// CLI only. No private key or account password enters or leaves this process.
use OCA\LabExchangeDav\Scope\ProjectCredential;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\ICertificateManager;
use OCP\Server;

require 'lib/base.php';
\OC_App::loadApps();
[$dns, $personal, $old, $next] = json_decode(stream_get_contents(STDIN), true, 3, JSON_THROW_ON_ERROR);
if (!is_bool($personal) || !is_string($dns)
    || !preg_match('/^exchange-dav-([a-f0-9]{32})\.coder-u-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\.svc$/D', $dns, $m)) {
    exit(10);
}
$sid = $m[1];
$cn = 'R50 ' . $sid;
foreach ([$old, $next] as $pem) {
    if (!is_string($pem) || strlen($pem) > 8192
        || !preg_match('~^-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]+-----END CERTIFICATE-----\n$~D', $pem)) {
        exit(11);
    }
    $info = openssl_x509_parse($pem);
    if (($info['subject']['CN'] ?? '') !== $cn
        || ($info['extensions']['basicConstraints'] ?? '') !== 'CA:TRUE, pathlen:0'
        || ($info['extensions']['nameConstraints'] ?? '') !== "Permitted:\n  DNS:" . $dns) {
        exit(11);
    }
}

$store = Server::get(ScopeStore::class);
$found = array_values(array_filter($store->all(),
    static fn ($s) => ($s['dns'] ?? '') === $dns || ($s['storage_id'] ?? '') === $sid));
if (count($found) !== 1 || ($found[0]['dns'] ?? '') !== $dns || ($found[0]['storage_id'] ?? '') !== $sid) {
    exit(12);
}
$scope = $found[0];
$credential = Server::get(ProjectCredential::class);
if ($personal) {
    $credential->renew($scope, $old, $next);
} else {
    // Existing Files External mounts use the instance store. Replace only the
    // original named entry; never import a missing or unscoped authority.
    if ($credential->read($scope) !== null) {
        exit(13);
    }
    $manager = Server::get(ICertificateManager::class);
    $name = 'exchange-' . $sid . '.crt';
    $matching = array_filter($manager->listCertificates(),
        static fn ($cert) => $cert->getName() === $name && $cert->getCommonName() === $cn);
    if (count($matching) !== 1) {
        exit(14);
    }
    $active = static function () use ($manager, $cn): string {
        $bundle = file_get_contents($manager->getAbsoluteBundlePath());
        preg_match_all('/-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----/s', $bundle, $certs);
        $matching = array_values(array_filter($certs[0],
            static fn ($pem) => (openssl_x509_parse($pem)['subject']['CN'] ?? '') === $cn));
        if (count($matching) !== 1) {
            exit(15);
        }
        return openssl_x509_fingerprint($matching[0], 'sha256');
    };
    $wanted = openssl_x509_fingerprint($next, 'sha256');
    if (!in_array($active(), [openssl_x509_fingerprint($old, 'sha256'), $wanted], true)) {
        exit(16);
    }
    // Rebuild on retry too. A process can die after writing the entry but
    // before the manager publishes its new bundle.
    if ($old !== $next) {
        $manager->addCertificate($next, $name);
    }
    if ($active() !== $wanted) {
        exit(17);
    }
}
echo 'ok';
