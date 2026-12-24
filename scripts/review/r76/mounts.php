<?php
declare(strict_types=1);

// Exercise the real NC34 constructor, provider, storage config and deletion event.
// This test never opens a DAV connection. All mounts and users belong to the
// throwaway SQLite instance created by local/cloud_instance.py.
use OCA\Files_External\Service\GlobalStoragesService;
use OCA\LabExchangeDav\Mount\PersonalProvider;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCA\LabExchangeDav\Storage\PersonalDAV;
use OCP\Files\Config\IMountProviderCollection;
use OCP\IConfig;
use OCP\IUserManager;
use OCP\Server;

function expectView(bool $ok, string $message): void {
    if (!$ok) {
        fwrite(STDERR, 'mount test: ' . $message . PHP_EOL);
        exit(2);
    }
}

$fixture = dirname(getcwd());
expectView(PHP_SAPI === 'cli' && str_starts_with(basename($fixture), 'lab-cloud-')
    && getcwd() === $fixture . '/nextcloud' && getenv('HOME') === $fixture, 'need isolated test instance');
require 'lib/base.php';
// Nextcloud's CLI handler may turn an uncaught exception into a logged event
// and exit successfully. Preserve the failing status without printing options.
set_exception_handler(static function (Throwable $e): void {
    fprintf(STDERR, "%s in %s line %d\n", get_class($e), basename($e->getFile()), $e->getLine());
    exit(3);
});
OC_App::loadApps();
$config = Server::get(IConfig::class);
expectView(in_array($config->getSystemValue('dbtype'), ['sqlite', 'sqlite3'], true), 'expected SQLite');
expectView(realpath($config->getSystemValue('datadirectory')) === $fixture . '/data',
    'unexpected temporary data directory');

$stores = Server::get(GlobalStoragesService::class);
$scopes = Server::get(ScopeStore::class);
$users = Server::get(IUserManager::class);
$collection = Server::get(IMountProviderCollection::class);
$owner = $users->get('student');
$peer = $users->get('peer');
expectView($owner !== null && $peer !== null && !$scopes->all()
    && !$stores->getAllGlobalStorages(), 'expected unused test accounts');
$views = static fn ($user) => $collection->getUserMountsForProviderClasses($user, [PersonalProvider::class]);
expectView(!$views($owner) && !$views($peer), 'unexpected views before grant');

$sid = str_repeat('1', 32);
$dns = 'exchange-dav-' . $sid . '.coder-u-11111111-2222-3333-4444-555555555555.svc';
$host = 'https://' . $dns . ':8443/student';
$root = '/' . $sid;
$key = 'views-' . $sid;
$app = 'lab_exchange_dav';
$add = static function () use ($stores, $scopes, $host, $root): int {
    $scopes->add('student', $host, $root);
    $config = $stores->createStorage('/我的实验文件', 'lab-exchange-dav', 'password::password',
        ['host' => $host, 'root' => $root, 'secure' => true, 'user' => 'student',
            'password' => bin2hex(random_bytes(18))],
        ['enable_sharing' => false, 'readonly' => false], ['student'], []);
    return $stores->addStorage($config)->getId();
};

$id = $add();
expectView(!$views($owner), 'parent mount must not opt in automatically');
$config->setAppValue($app, $key, (string)$id);
$mounts = $views($owner);
expectView(count($mounts) === 2 && !$views($peer), 'expected two owner-only mounts');
$expected = ['我的项目' => 'projects', '训练结果' => 'runs'];
foreach ($mounts as $mount) {
    $name = basename($mount->getMountPoint());
    expectView(isset($expected[$name]) && $mount->getMountPoint() === '/student/files/' . $name . '/'
        && $mount->getMountProvider() === PersonalProvider::class, 'incorrect view path');
    $storage = $mount->getStorage();
    $view = $expected[$name];
    expectView($storage && $storage->instanceOfStorage(PersonalDAV::class)
        && str_ends_with($storage->getId(), $root . '-' . $view . '/')
        && !$storage->needsPartFile() && !$storage->isSharable('') && !$storage->isDeletable('')
        && $mount->getOption('enable_sharing', true) === false
        && $mount->getOption('readonly', null) === ($view === 'runs'), 'incorrect view options');
    if ($view === 'runs') {
        expectView(!$storage->isUpdatable('') && !$storage->isCreatable(''), 'writable results');
    }
    unset($expected[$name]);
}
expectView(!$expected, 'missing view');

$stores->removeStorage($id);
expectView(!$scopes->all() && $config->getAppValue($app, $key, '') === '' && !$views($owner),
    'deleting the parent did not revoke both views');
$replacement = $add();
expectView($replacement !== $id && !$views($owner), 'new grant inherited prior authorization');
$config->setAppValue($app, $key, (string)$id);
expectView(!$views($owner), 'old mount id accepted');
$config->setAppValue($app, $key, (string)$replacement);
expectView(count($views($owner)) === 2 && !$views($peer), 'explicit reactivation failed');
$stores->removeStorage($replacement);
expectView(!$views($owner) && !$scopes->all(), 'test cleanup failed');
fwrite(STDOUT, "verified\n");
