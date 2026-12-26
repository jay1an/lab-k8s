<?php
// Executed with the installed Nextcloud CLI, no web route and no session impersonation.
declare(strict_types=1);
require 'lib/base.php';
\OC_App::loadApps();

use OCA\LabPapers\Identity\Directory;
use OCA\LabPapers\Workflow\ArchiveState;
use OCA\LabPapers\Workflow\GraduationGate;
use OCP\Server;
use OCP\IUserManager;
use OCP\IGroupManager;
use OC\Authentication\Token\IProvider;

$input = json_decode(stream_get_contents(STDIN), true, flags: JSON_THROW_ON_ERROR);
$op = $input['action'];
$uid = $input['uid'];
$admin = $input['admin'];
$directory = Server::get(Directory::class);
if (!preg_match('/^[0-9a-f]{64}$/D', $uid) || $admin === $uid || !$directory->profile($admin)['admin']) exit(10);
$user = Server::get(IUserManager::class)->get($uid);
// Check even a missing directory user. An unavailable service cannot certify graduation.
if ($op === 'papers' || $op === 'retire') {
    try {
        $state = new ArchiveState(Server::get(\OCP\IConfig::class));
        $gate = new GraduationGate($state, $uid);
        $status = $gate->reserve();
    } catch (\Throwable) {
        exit(22);
    }
    if ($op === 'papers' || $status !== 'clear') {
        echo json_encode(['papers' => $status]);
        exit;
    }
}
if (!$user) {
    echo json_encode(['exists' => false]);
    exit;
}
if ($user->getUID() !== $uid || Server::get(IGroupManager::class)->isAdmin($uid)) exit(11);
$profile = $directory->profile($uid);
if ($profile['teacher'] || $profile['admin'] || ($profile['active'] && !$profile['student'])) exit(12);

function advisors(Directory $directory, string $admin, string $uid): array {
    $rows = $directory->bindings($admin, $uid);
    if ($rows['total'] > 1) exit(13);
    $ids = array_column($rows['items'][0]['advisors'] ?? [], 'uid');
    sort($ids, SORT_STRING);
    return $ids;
}

$current = advisors($directory, $admin, $uid);
if ($op === 'assign') {
    if (!$profile['active']) exit(14);
    $next = $input['desired'];
    if ($current !== $next) {
        if ($current !== $input['expected']) exit(15);
        foreach ($next as $teacher) {
            if (!$directory->profile($teacher)['teacher']) exit(16);
        }
        $directory->assign($admin, $uid, $next, $input['reason']);
        $current = advisors($directory, $admin, $uid);
        if ($current !== $next) exit(17);
    }
} elseif ($op === 'retire') {
    if ($current) exit(15);
    // Only revoke authentication. Never delete an account or issue a device wipe.
    if ($profile['active']) $user->setEnabled(false);
    $provider = Server::get(IProvider::class);
    foreach ($provider->getTokenByUser($uid) as $token) {
        if ($token->getUID() !== $uid) exit(18);
        $provider->invalidateTokenById($uid, $token->getId());
    }
    if ($user->isEnabled() || count($provider->getTokenByUser($uid))) exit(19);
} elseif ($op !== 'read') {
    exit(20);
}

$sid = $input['storage'] ?? '';
$views = '';
if ($sid !== '') {
    if (!preg_match('/^[0-9a-f]{32}$/D', $sid)) exit(21);
    $views = Server::get(\OCP\IConfig::class)->getAppValue('lab_exchange_dav', 'views-'.$sid, '');
}
echo json_encode(['exists' => true, 'active' => $user->isEnabled(), 'advisors' => $current, 'views' => $views]);
