<?php
declare(strict_types=1);

$_SERVER['SCRIPT_FILENAME'] = getcwd() . '/occ';
$_SERVER['SCRIPT_NAME'] = '/occ';
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['HTTP_HOST'] = 'localhost';
define('OC_CONSOLE', true);
require_once 'lib/base.php';
ini_set('display_errors','1'); error_reporting(E_ALL);
set_exception_handler(function (Throwable $e): void { fwrite(STDERR, get_class($e).': '.$e->getMessage()."\n"); exit(1); });
\OC_App::loadApp('lab_papers');

use OCA\LabPapers\Identity\Directory;
use OCA\LabPapers\Identity\IdentityException;
use OCP\IConfig;
use OCP\IGroupManager;
use OCP\IUserManager;
use OCP\IUserSession;

function ok(bool $condition, string $message): void {
    if (!$condition) throw new RuntimeException($message);
}
function expectCode(callable $fn, string $code): void {
    try { $fn(); } catch (IdentityException $e) { ok($e->errorCode === $code, "expected $code got {$e->errorCode}"); return; }
    throw new RuntimeException("expected IdentityException $code");
}
function actor(IUserSession $session, IUserManager $users, string $uid): void {
    $u = $users->get($uid);
    ok($u !== null, "missing actor $uid");
    $session->setUser($u);
}

$users = \OCP\Server::get(IUserManager::class);
$groups = \OCP\Server::get(IGroupManager::class);
$session = \OCP\Server::get(IUserSession::class);
$config = \OCP\Server::get(IConfig::class);
$dir = new Directory($users, $groups, $session, $config);

// Seed first-login epochs on the durable accounts, as real OIDC logins do.
foreach (['s1','s2','s3','t1','t2','t3','dual','archive-admin','reuse'] as $uid) {
    $u = $users->get($uid);
    ok($u !== null, "seed user $uid");
    $u->updateLastLoginTimestamp();
}
$users->get('inactive')->setEnabled(false);

actor($session, $users, 's1');
$p1 = $dir->profile('s1');
$p2 = $dir->profile('s2');
ok($p1['uid'] !== $p2['uid'] && $p1['login'] !== $p2['login'], 'same-name accounts must disambiguate by uid/login');
ok($p1['name'] === $p2['name'] && $p1['name'] === '张伟', 'same display name retained');
ok($p1['named'] === true && $p1['student'] === true && $p1['teacher'] === false, 'trusted student profile');
ok($dir->profile('missing')['active'] === false && $dir->profile('missing')['named'] === false, 'missing user denied');
ok($dir->profile('nameless')['named'] === false, 'login fallback is not a trusted name');
$config->setSystemValue('allow_user_to_change_display_name', true);
ok($dir->profile('s1')['named'] === false, 'self-editable display name must not be trusted');
$config->setSystemValue('allow_user_to_change_display_name', false);
$dual = $dir->profile('dual');
ok($dual['student'] && $dual['teacher'], 'dual role projection');

// Only self/admin can read a student's advisors; non-admin unrelated user gets none.
ok($dir->advisors('s2') === [], 'student cannot list another student advisors');

actor($session, $users, 'plain');
expectCode(fn() => $dir->people('plain', 10), 'admin_required');
expectCode(fn() => $dir->assign('plain', 's1', ['t1'], 'no'), 'admin_required');

actor($session, $users, 'archive-admin');
$dir->assign('archive-admin', 's1', ['t1','t2'], 'initial assignment');
$dir->assign('archive-admin', 's2', ['t1'], 'second student');
$dir->assign('archive-admin', 's3', ['t2'], 'third student');
$dir->assign('archive-admin', 'dual', ['t1'], 'dual owner');
ok($dir->bindings('archive-admin', 's1')['items'][0]['advisors'][0]['uid'] === 't1', 'binding persists');
$audit = $dir->audit('archive-admin', 100)['items'];
ok(count($audit) >= 4 && $audit[0]['actor'] === 'archive-admin', 'admin audit recorded');

// Multiple advisors, cross-advisor rejection, self-review and teacher scope.
actor($session, $users, 's1');
ok($dir->myStudents() === [], 'student has no teacher roster');
$s1Advisors = $dir->advisors('s1');
ok(count($s1Advisors) === 2 && $s1Advisors[0]['uid'] !== $s1Advisors[1]['uid'], 'multiple advisors visible to owner');
actor($session, $users, 't1');
ok($dir->canReview('t1', 's1', 't1') === true, 'assigned advisor can review');
ok(count($dir->advisors('s1')) === 2, 'assigned teacher can resolve co-advisors');
$names = $dir->myStudents();
ok(count($names) === 3 && count(array_keys($names, '张伟', true)) === 2, 'current names only, preserve same-name students');
actor($session, $users, 't3');
ok($dir->advisors('s1') === [], 'unassigned teacher cannot list advisors');
ok($dir->myStudents() === [], 'unbound teacher receives no student names');
actor($session, $users, 't1');
ok($dir->canReview('t1', 's1', 't2') === false, 'advisor argument must match actor');
ok($dir->canReview('t3', 's1', 't3') === false, 'unassigned teacher rejected');
ok($dir->canReview('t1', 's2', 't1') === true, 'second binding works');
ok($dir->canReview('t2', 's2', 't2') === false, 'cross-advisor rejected');
ok($dir->canReview('t1', 's1', '') === false, 'missing advisor argument rejected');
ok($dir->canReview('s1', 's1', 's1') === false, 'self review rejected');
actor($session, $users, 'archive-admin');
ok($dir->canReview('archive-admin', 's1', '') === true, 'archive admin independent review');
ok($dir->canReview('archive-admin', 'archive-admin', '') === false, 'admin self review rejected');
actor($session, $users, 't1');
ok($dir->canReview('t2', 's1', 't2') === false, 'session actor mismatch rejected');
// Dual role account can review where assigned, but not itself.
actor($session, $users, 'archive-admin');
$dir->assign('archive-admin', 's3', ['dual'], 'dual advisor');
actor($session, $users, 'dual');
ok($dir->profile('dual')['student'] && $dir->profile('dual')['teacher'], 'dual flags remain');
ok($dir->canReview('dual', 's3', 'dual') === true, 'dual-role teacher can review other student');
ok($dir->canReview('dual', 'dual', 'dual') === false, 'dual-role self review rejected');

// Revoke through the admin; the old teacher session loses access immediately.
actor($session, $users, 't1');
ok($dir->canReview('t1', 's1', 't1') === true, 'pre-revoke access');
actor($session, $users, 'archive-admin');
$dir->revoke('archive-admin', 's1', 't1', 'advisor changed');
actor($session, $users, 't1');
ok($dir->canReview('t1', 's1', 't1') === false, 'revoked session denied');
ok(count($dir->myStudents()) === 2, 'revoked name removed in the same session');
ok($dir->advisors('s1') === [], 'unrelated user cannot see advisors after revoke');
actor($session, $users, 's1');
ok(count($dir->advisors('s1')) === 1 && $dir->advisors('s1')[0]['uid'] === 't2', 'owner sees remaining advisor');
// Old session/app password is represented by the still-set session object.
ok($dir->canReview('t1', 's1', 't1') === false, 'old session cannot regain access');

// Rename keeps old audit snapshots immutable while current profile changes.
actor($session, $users, 'archive-admin');
$beforeAudit = $dir->audit('archive-admin', 100)['items'];
$initial = null;
foreach ($beforeAudit as $entry) {
    if (($entry['student']['uid'] ?? '') === 's1' && ($entry['reason'] ?? '') === 'initial assignment') { $initial = $entry; break; }
}
ok($initial !== null && $initial['student']['name'] === '张伟', 'initial identity snapshot exists');
$s1 = $users->get('s1');
$s1->setDisplayName('张伟新');
$dir->assign('archive-admin', 's1', ['t2','t3'], 'rename after assignment');
ok($dir->profile('s1')['name'] === '张伟新' && $dir->profile('s1')['named'] === true, 'new trusted name');
$afterAudit = $dir->audit('archive-admin', 100)['items'];
ok($afterAudit[0]['student']['name'] === '张伟新', 'new audit uses new name snapshot');
ok(array_column($afterAudit[0]['before'], 'uid') === ['t2'] && array_column($afterAudit[0]['after'], 'uid') === ['t2','t3'], 'reassign audit before/after diff');
$old = null;
foreach ($afterAudit as $entry) if (($entry['id'] ?? '') === $initial['id']) $old = $entry;
ok($old !== null && $old['student']['name'] === '张伟', 'historical snapshot was not rewritten');

// Batch preflight/import failure must write nothing; valid import is atomic.
$bindingsBefore = $dir->bindings('archive-admin', null, 200);
$auditBefore = $dir->audit('archive-admin', 200);
expectCode(fn() => $dir->import('archive-admin', [
    ['student' => 's1', 'advisors' => ['t1']],
    ['student' => 'inactive', 'advisors' => ['t1']],
], 'batch'), 'student_unavailable');
ok($dir->bindings('archive-admin', null, 200) === $bindingsBefore, 'failed import rolled back bindings');
ok($dir->audit('archive-admin', 200) === $auditBefore, 'failed import rolled back audit');
expectCode(fn() => $dir->import('archive-admin', [
    ['student' => 's1', 'advisors' => ['t1','t1']],
], 'batch'), 'duplicate_advisor');
expectCode(fn() => $dir->import('archive-admin', [
    ['student' => 's1', 'advisors' => ['t1']],
    ['student' => 's1', 'advisors' => ['t2']],
], 'batch'), 'duplicate_import_student');
$preview = $dir->previewImport('archive-admin', [['student' => 's3', 'advisors' => ['t1','dual']]]);
ok($preview['valid'] === true && count($preview['changes']) === 1, 'preview validates without writing');
ok($dir->bindings('archive-admin', 's3')['items'][0]['advisors'][0]['uid'] === 'dual', 'preview did not write');
$imported = $dir->import('archive-admin', [
    ['student' => 's2', 'advisors' => ['t1','t2']],
    ['student' => 'dual', 'advisors' => ['t2']],
], 'batch import');
ok($imported['changed'] === 2 && $imported['unchanged'] === 0, 'valid batch imported atomically');
ok(count($dir->bindings('archive-admin', 's2')['items'][0]['advisors']) === 2, 'batch binding visible');

// Pagination and pending-name discovery are admin-only projections.
$people = $dir->people('archive-admin', 2);
ok(count($people['items']) === 2 && $people['nextCursor'] !== null && $people['total'] >= 6, 'people pagination');
$people2 = $dir->people('archive-admin', 2, $people['nextCursor']);
ok($people2['items'][0]['profile']['uid'] !== $people['items'][0]['profile']['uid'], 'cursor advances');
$pending = $dir->people('archive-admin', 50, '', '', false);
ok(count($pending['items']) >= 1 && $pending['items'][0]['profile']['named'] === false, 'pending untrusted names discoverable');

$page = $dir->directoryPage('archive-admin', 2);
ok(count($page['items']) === 2 && $page['nextCursor'] !== null && $page['total'] >= 6, 'directoryPage pagination');
ok(isset($page['items'][0]['uid'], $page['items'][0]['student'], $page['items'][0]['teacher'], $page['items'][0]['advisors']) && !isset($page['items'][0]['profile']), 'directoryPage flat profile + advisors');
$siblings = $dir->directoryPage('archive-admin', 50, '', '张伟');
ok(count($siblings['items']) === 2 && $siblings['items'][0]['uid'] !== $siblings['items'][1]['uid'], 'same display names remain distinct');
$unbound = $dir->directoryPage('archive-admin', 50, '', 'unbound');
ok(count($unbound['items']) === 1 && $unbound['items'][0]['student'] === true && $unbound['items'][0]['advisors'] === [], 'unbound student included with empty advisors');
$teachers = $dir->directoryPage('archive-admin', 50, '', '王老师');
ok(count($teachers['items']) === 1 && $teachers['items'][0]['teacher'] === true, 'teacher selection included');
ok($dir->canAssignAdvisor('archive-admin', 's1', 't2') === true, 'bound advisor is an eligible reassignment target');
ok($dir->canAssignAdvisor('archive-admin', 's2', 't3') === false, 'unbound teacher cannot be silently assigned to a paper');
ok($dir->canReassign('archive-admin', 's2', 't3') === false, 'reassign guard mirrors candidate check');

// Reused login/UID after deletion must not inherit the old relation.
actor($session, $users, 'archive-admin');
$oldReuse = $users->get('reuse');
$oldReuse->updateLastLoginTimestamp();
$dir->assign('archive-admin', 'reuse', ['t1'], 'old account binding');
$oldStamp = $oldReuse->getFirstLogin();
ok($oldStamp > 0, 'old reuse account has a durable epoch');
$oldReuse->delete();
$newReuse = $users->createUser('reuse', 'R46-Temp-reuse-new-9x');
ok($newReuse !== null, 'recreate reuse account');
$newReuse->setDisplayName('可复用账号');
$groups->get('lab-students')->addUser($newReuse);
$newReuse->setEnabled(true);
ok($dir->advisors('reuse') === [], 'reused login did not inherit advisors');
ok($dir->canReview('t1', 'reuse', 't1') === false, 'reused login relation invalid');

// Invalid group/disabled actors and read failures fail closed.
$disabled = $users->get('inactive');
ok($disabled !== null && $disabled->isEnabled() === false, 'disabled seed');
expectCode(fn() => $dir->assign('archive-admin', 'inactive', ['t1'], 'disabled'), 'student_unavailable');
actor($session, $users, 't1');
ok($dir->canReview('t1', 'inactive', 't1') === false, 'disabled owner denied');
$groups->get('lab-teachers')->removeUser($users->get('t1'));
actor($session, $users, 't1');
ok($dir->canReview('t1', 's1', 't1') === false, 'teacher group removal denied');
$groups->get('lab-teachers')->addUser($users->get('t1'));

// Revocation is idempotent and cannot be performed without admin/reason.
actor($session, $users, 't1');
expectCode(fn() => $dir->revoke('t1', 's1', 't1', 'no'), 'admin_required');
actor($session, $users, 'archive-admin');
expectCode(fn() => $dir->assign('archive-admin', 's1', ['t1'], ''), 'reason_required');

echo json_encode([
    'ok' => true,
    'same_name' => [$p1['uid'], $p2['uid']],
    'named' => true,
    'advisors_multi' => count($s1Advisors),
    'audit_preserved' => true,
    'import_rollback' => true,
    'reuse_login_isolated' => true,
    'pagination_total' => $people['total'],
], JSON_UNESCAPED_UNICODE) . "\n";
