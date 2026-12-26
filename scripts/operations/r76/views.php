<?php
declare(strict_types=1);

use OCA\LabExchangeDav\Mount\PersonalProvider;
use OCA\LabExchangeDav\Scope\ProjectCredential;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\Files\Config\IMountProviderCollection;
use OCP\Files\IRootFolder;
use OCP\IConfig;
use OCP\IUserManager;
use OCP\Server;

// stdin only. Pass either an exact external mount ID, or an independent
// service host and (during activation) the owner-specific DAV password.
require 'lib/base.php';
set_exception_handler(static function (Throwable $e): void {
    fwrite(STDERR, get_class($e) . PHP_EOL);
    exit(20);
});
\OC_App::loadApps();
$input = json_decode(stream_get_contents(STDIN), true, 8, JSON_THROW_ON_ERROR);
[$action, $uid, $id, $sid] = $input;
if (!in_array($action, ['enable', 'refresh', 'check', 'off', 'preflight'], true)
    || !is_string($sid) || !preg_match('/^[0-9a-f]{32}$/D', $sid)) exit(10);
$user = Server::get(IUserManager::class)->get($uid);
$config = Server::get(IConfig::class);
$collection = Server::get(IMountProviderCollection::class);
$provider = PersonalProvider::class;
if (!in_array($provider, array_map('get_class', $collection->getProviders()), true)) exit(11);
if (!$user || $user->getUID() !== $uid || (!$user->isEnabled() && $action !== 'off')) exit(12);
$key = 'views-' . $sid;
$app = 'lab_exchange_dav';
$mountId = $config->getAppValue($app, $key, '');
$projectsOnly = $id === null;
if ($projectsOnly) {
    if ($mountId !== '' || count($input) !== 7) exit(13);
    [, , , , $host, $password, $ca] = $input;
    $scopes = Server::get(ScopeStore::class);
    $credential = Server::get(ProjectCredential::class);
    $scope = $scopes->normalize($uid, $host, '/' . $sid);
    $bound = false;
    foreach ($scopes->all() as $entry) {
        if ($entry['owner'] !== $uid && $entry['storage_id'] !== $sid) continue;
        if ($entry !== $scope || $bound) exit(13);
        $bound = true;
    }
    $saved = $credential->read($scope);
    if ($saved !== null && !$bound) exit(13);
    if ($saved !== null && $action === 'enable' && (!hash_equals($saved['password'], $password) || $saved['ca'] !== $ca)) exit(13);
    $active = $saved !== null;
} else {
    if (!is_string($id) || !preg_match('/^[1-9][0-9]*$/D', $id)
        || count($input) !== 4 || ($mountId !== '' && $mountId !== $id)) exit(13);
    $active = $mountId !== '';
}

if ($action === 'off') {
    if ($projectsOnly) {
        $scopes->revoke($uid, $host, '/' . $sid);
    } else {
        $config->deleteAppValue($app, $key);
    }
    $collection->getMountCache()->registerMounts($user, [], [$provider]);
    echo 'off';
    exit;
}
if (!$active) {
    $folder = Server::get(IRootFolder::class)->getUserFolder($uid);
    foreach ($provider::FOLDERS as $label) {
        if ($folder->nodeExists($label)) exit(14);
    }
    if ($action !== 'enable') {
        echo 'off';
        exit;
    }
    if ($projectsOnly) {
        $scopes->add($uid, $host, '/' . $sid);
        $credential->install($scope, $password, $ca);
    } else {
        $config->setAppValue($app, $key, $id);
    }
    echo 'enabled';
    exit;
}
if ($action === 'preflight') {
    echo 'active';
    exit;
}
$mounts=$collection->getUserMountsForProviderClasses($user,[$provider]);
if (count($mounts)!==2) exit(15);
$expected = ['我的项目'=>7,'训练结果'=>1];
$ids=[];
foreach ($mounts as $mount) {
    $name = basename($mount->getMountPoint());
    $storage = $mount->getStorage();
    if (!isset($expected[$name]) || $mount->getMountPoint()!=='/'.$uid.'/files/'.$name.'/' ||
        $mount->getMountProvider()!==$provider || $mount->getOption('enable_sharing',true)!==false ||
        !$storage || !$storage->file_exists('') || !$storage->is_dir('')) exit(16);
    if ($storage->getPermissions('')!==$expected[$name] || $storage->isSharable('')) exit(17);
    // The mount cache skips providers whose storage root has no ID yet.
    // Register only the two roots, never walk an owner's project tree.
    if (in_array($action, ['enable', 'refresh'], true) && $mount->getStorageRootId()<1) {
        $storage->getScanner()->scanFile('');
    }
    if ($mount->getStorageRootId()<1) exit(19);
    $ids[]=$storage->getId();
    unset($expected[$name]);
}
if ($expected || count(array_unique($ids))!==2) exit(18);
if ($action==='refresh') $collection->getMountCache()->registerMounts($user,$mounts,[$provider]);
echo "active";
