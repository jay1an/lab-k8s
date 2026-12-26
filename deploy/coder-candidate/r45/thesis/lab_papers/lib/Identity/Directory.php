<?php
declare(strict_types=1);

namespace OCA\LabPapers\Identity;

use OCP\IConfig;
use OCP\IUser;
use OCP\IUserManager;
use OCP\IUserSession;
use OCP\IGroupManager;

/**
 * Server-side identity projection and audited student/advisor relations.
 *
 * The class never accepts a name from a request: names come from the Nextcloud
 * account (synchronized by user_oidc) and groups come from the trusted group
 * backend. Relations are stored in a private application directory, outside
 * papers and public data. Historical audit snapshots are append-only.
 */
final class Directory {
    private const STATE_VERSION = 1;
    private const MAX_PAGE = 200;
    private const MAX_REASON = 500;

    public function __construct(
        private IUserManager $users,
        private IGroupManager $groups,
        private IUserSession $session,
        private IConfig $config,
    ) {}

    /** Also validates frozen participant names before a review is approved. */
    public static function isPersonalName(string $name): bool {
        return preg_match('/\p{L}/u', $name) === 1
            && !str_contains($name, '@')
            && !preg_match('/^\s*(?:[0-9]+\s*)?(?:同学|老师)\s*$/uD', $name);
    }

    /** Current profile for a Nextcloud UID (issuer/sub is resolved by user_oidc). */
    public function profile(string $uid): array {
        try {
            $user = $this->users->get($uid);
            if ($user === null) {
                return $this->emptyProfile($uid);
            }
            $login = $user->getUID();
            $name = trim((string)$user->getDisplayName());
            if ($name === $login || $name === $uid) $name = '';
            // Unnamed portal accounts use @login with a role title. They
            // can save drafts, but a handle cannot identify an author.
            $named = self::isPersonalName($name) && !$user->canChangeDisplayName();
            $active = $user->isEnabled();
            return [
                'uid' => $login,
                'name' => $name,
                'login' => $login,
                'named' => $named,
                'student' => $active && $this->inConfiguredGroup($login, 'student_group', '/lab-students'),
                'teacher' => $active && $this->inConfiguredGroup($login, 'teacher_group', '/lab-teachers'),
                'admin' => $active && $this->isAdmin($login),
                'active' => $active,
            ];
        } catch (\Throwable) {
            return $this->emptyProfile($uid);
        }
    }

    /** Active advisors currently bound to a student; only self/admin may read. */
    public function advisors(string $studentUid): array {
        try {
            $state = $this->readState();
            $actor = $this->sessionUid();
            if ($actor !== null && $actor !== $studentUid && !$this->isAdmin($actor)) {
                $boundForActor = $state['bindings'][$studentUid]['advisors'] ?? [];
                if (!$this->bindingCurrent($studentUid, $state['bindings'][$studentUid] ?? null) ||
                    !$this->inConfiguredGroup($actor, 'teacher_group', '/lab-teachers') ||
                    !in_array($actor, $boundForActor, true)) {
                    return [];
                }
            }
            $student = $this->users->get($studentUid);
            if ($student === null || !$student->isEnabled() ||
                !$this->inConfiguredGroup($studentUid, 'student_group', '/lab-students')) {
                return [];
            }
            if (!$this->bindingCurrent($studentUid, $state['bindings'][$studentUid] ?? null)) return [];
            $bound = $state['bindings'][$studentUid]['advisors'] ?? [];
            $out = [];
            foreach ($bound as $advisorUid) {
                if (!is_string($advisorUid) || $advisorUid === '' || $advisorUid === $studentUid) continue;
                $advisor = $this->users->get($advisorUid);
                if ($advisor === null || !$advisor->isEnabled() ||
                    !$this->inConfiguredGroup($advisorUid, 'teacher_group', '/lab-teachers')) continue;
                $out[] = $this->snapshot($advisorUid);
            }
            return $out;
        } catch (\Throwable) {
            return [];
        }
    }

    /** Only the signed-in teacher's current students, including those without a submission. */
    public function myStudents(): array {
        $teacher = $this->sessionUid();
        if (!$teacher || !$this->profile($teacher)['teacher']) return [];
        $state = $this->readState();
        $names = [];
        foreach ($state['bindings'] as $uid => $row) {
            $uid = (string)$uid;
            if ($uid === $teacher || !is_array($row['advisors'] ?? null) ||
                !in_array($teacher, $row['advisors'], true) || !$this->bindingCurrent($uid, $row)) continue;
            $student = $this->profile($uid);
            if (!$student['student']) continue;
            $names[] = $student['named'] ? $student['name'] : '姓名待确认';
        }
        sort($names, SORT_STRING);
        return $names;
    }

    /** Whether actor may review this owner's paper as the assigned advisor/admin. */
    public function canReview(string $actorUid, string $ownerUid, string $advisorUid): bool {
        try {
            if ($actorUid === '' || $ownerUid === '' || $actorUid === $ownerUid) return false;
            $session = $this->sessionUid();
            if ($session !== null && $session !== $actorUid) return false;
            $actor = $this->users->get($actorUid);
            $owner = $this->users->get($ownerUid);
            if ($actor === null || $owner === null || !$actor->isEnabled() || !$owner->isEnabled()) return false;
            if ($this->isAdmin($actorUid)) return true;
            if (!$this->inConfiguredGroup($actorUid, 'teacher_group', '/lab-teachers')) return false;
            if (!$this->inConfiguredGroup($ownerUid, 'student_group', '/lab-students')) return false;
            if ($advisorUid !== $actorUid) return false;
            $state = $this->readState();
            if (!$this->bindingCurrent($ownerUid, $state['bindings'][$ownerUid] ?? null)) return false;
            $bound = $state['bindings'][$ownerUid]['advisors'] ?? [];
            return is_array($bound) && in_array($actorUid, $bound, true);
        } catch (\Throwable) {
            return false;
        }
    }

    /** Replace the full advisor set for one student, atomically with audit. */
    public function assign(string $adminUid, string $studentUid, array $advisorUids, string $reason): void {
        $this->requireAdmin($adminUid);
        $reason = $this->reason($reason);
        $this->withState(true, function (array &$state) use ($adminUid, $studentUid, $advisorUids, $reason): void {
            [$student, $advisors] = $this->validateAssignment($studentUid, $advisorUids);
            $this->setBinding($state, $adminUid, $student, $advisors, $reason, 'assign');
        });
    }

    /** Remove one advisor; idempotent when the relation is already absent. */
    public function revoke(string $adminUid, string $studentUid, string $advisorUid, string $reason): void {
        $this->requireAdmin($adminUid);
        $reason = $this->reason($reason);
        $this->withState(true, function (array &$state) use ($adminUid, $studentUid, $advisorUid, $reason): void {
            $student = $this->users->get($studentUid);
            if ($student === null) throw new IdentityException('student_not_found', 'Student account does not exist', 404);
            $before = $state['bindings'][$studentUid]['advisors'] ?? [];
            if (!is_array($before)) $before = [];
            $after = array_values(array_filter($before, static fn($v) => $v !== $advisorUid));
            if (count($after) === count($before)) return;
            $this->storeChangedBinding($state, $adminUid, $studentUid, $before, $after, $reason, 'revoke');
        });
    }

    /** Paginated admin directory; returns profiles plus current advisor UIDs. */
    public function people(string $adminUid, int $limit = 50, string $cursor = '', string $query = '', ?bool $named = null): array {
        $this->requireAdmin($adminUid);
        $limit = $this->limit($limit);
        $offset = $this->cursorOffset($cursor);
        $query = trim($query);
        $all = [];
        foreach ($this->users->search($query) as $user) {
            if (!$user instanceof IUser) continue;
            $profile = $this->profile($user->getUID());
            if ($named !== null && $profile['named'] !== $named) continue;
            $all[] = ['profile' => $profile, 'advisors' => $this->bindingAdvisors($profile['uid'])];
        }
        usort($all, static fn(array $a, array $b): int => strcmp((string)$a['profile']['uid'], (string)$b['profile']['uid']));
        $total = count($all);
        $items = array_slice($all, $offset, $limit);
        $next = $offset + count($items) < $total ? $this->encodeCursor($offset + count($items)) : null;
        return ['items' => $items, 'total' => $total, 'nextCursor' => $next];
    }

    /** Admin directory page for W2/W4: flat profile fields plus advisor briefs. */
    public function directoryPage(string $adminUid, int $limit = 50, string $cursor = '', string $query = ''): array {
        $this->requireAdmin($adminUid);
        $limit = $this->limit($limit);
        $offset = $this->cursorOffset($cursor);
        $query = trim($query);
        $rows = [];
        foreach ($this->users->search($query) as $user) {
            if (!$user instanceof IUser) continue;
            $profile = $this->profile($user->getUID());
            $profile['advisors'] = $this->advisors($profile['uid']);
            $rows[] = $profile;
        }
        usort($rows, static fn(array $a, array $b): int => strcmp((string)$a['uid'], (string)$b['uid']));
        $total = count($rows);
        $items = array_slice($rows, $offset, $limit);
        $next = $offset + count($items) < $total ? $this->encodeCursor($offset + count($items)) : null;
        return ['items' => $items, 'total' => $total, 'nextCursor' => $next];
    }

    /** Server-side reassignment guard: only a current bound teacher may become
     * the paper's advisor. Admin must first add a new candidate with assign(). */
    public function canAssignAdvisor(string $adminUid, string $studentUid, string $advisorUid): bool {
        try {
            $this->requireAdmin($adminUid);
            if ($studentUid === '' || $advisorUid === '' || $advisorUid === $studentUid) return false;
            $student = $this->users->get($studentUid);
            $advisor = $this->users->get($advisorUid);
            if ($student === null || $advisor === null || !$student->isEnabled() || !$advisor->isEnabled()) return false;
            if (!$this->inConfiguredGroup($studentUid, 'student_group', '/lab-students') ||
                !$this->inConfiguredGroup($advisorUid, 'teacher_group', '/lab-teachers')) return false;
            $state = $this->readState();
            return $this->bindingCurrent($studentUid, $state['bindings'][$studentUid] ?? null) &&
                in_array($advisorUid, $state['bindings'][$studentUid]['advisors'] ?? [], true);
        } catch (\Throwable) {
            return false;
        }
    }

    /** Alias used by W2 reassign handlers. */
    public function canReassign(string $adminUid, string $studentUid, string $advisorUid): bool {
        return $this->canAssignAdvisor($adminUid, $studentUid, $advisorUid);
    }

    /** Paginated existing bindings with pinned identity snapshots resolved now. */
    public function bindings(string $adminUid, ?string $studentUid = null, int $limit = 50, string $cursor = ''): array {
        $this->requireAdmin($adminUid);
        $limit = $this->limit($limit);
        $offset = $this->cursorOffset($cursor);
        $state = $this->readState();
        $rows = [];
        foreach ($state['bindings'] as $sid => $row) {
            if ($studentUid !== null && $sid !== $studentUid) continue;
            $rows[] = $this->bindingRow((string)$sid, $row);
        }
        usort($rows, static fn(array $a, array $b): int => strcmp((string)$a['student']['uid'], (string)$b['student']['uid']));
        $total = count($rows);
        $items = array_slice($rows, $offset, $limit);
        $next = $offset + count($items) < $total ? $this->encodeCursor($offset + count($items)) : null;
        return ['items' => $items, 'total' => $total, 'nextCursor' => $next];
    }

    /** Newest-first immutable audit pagination. */
    public function audit(string $adminUid, int $limit = 50, string $cursor = ''): array {
        $this->requireAdmin($adminUid);
        $limit = $this->limit($limit);
        $offset = $this->cursorOffset($cursor);
        $state = $this->readState();
        $rows = array_reverse($state['audit']);
        $total = count($rows);
        $items = array_slice($rows, $offset, $limit);
        $next = $offset + count($items) < $total ? $this->encodeCursor($offset + count($items)) : null;
        return ['items' => $items, 'total' => $total, 'nextCursor' => $next];
    }

    /** Dry-run batch assignment with the same validation as import(). */
    public function previewImport(string $adminUid, array $rows): array {
        $this->requireAdmin($adminUid);
        $normalized = $this->preflightRows($rows);
        $state = $this->readState();
        $changes = [];
        foreach ($normalized as $row) {
            $before = $state['bindings'][$row['student']]['advisors'] ?? [];
            if ($before !== $row['advisors']) {
                $changes[] = ['student' => $row['student'], 'before' => $before, 'after' => $row['advisors']];
            }
        }
        return ['valid' => true, 'rows' => $normalized, 'changes' => $changes];
    }

    /** Atomic batch import; any invalid row aborts before the state is written. */
    public function import(string $adminUid, array $rows, string $reason): array {
        $this->requireAdmin($adminUid);
        $reason = $this->reason($reason);
        $normalized = $this->preflightRows($rows);
        $changed = 0;
        $unchanged = 0;
        $this->withState(true, function (array &$state) use ($adminUid, $normalized, $reason, &$changed, &$unchanged): void {
            foreach ($normalized as $row) {
                $before = $state['bindings'][$row['student']]['advisors'] ?? [];
                if ($before === $row['advisors']) { $unchanged++; continue; }
                $this->storeChangedBinding($state, $adminUid, $row['student'], $before, $row['advisors'], $reason, 'import');
                $changed++;
            }
        });
        return ['changed' => $changed, 'unchanged' => $unchanged];
    }

    /** Profiles for the current binding without exposing other users. */
    private function bindingRow(string $studentUid, array $row): array {
        $advisors = [];
        foreach (($row['advisors'] ?? []) as $uid) {
            if (is_string($uid)) $advisors[] = $this->brief($uid);
        }
        return ['student' => $this->brief($studentUid), 'advisors' => $advisors,
            'updatedAt' => $row['updated_at'] ?? null, 'updatedBy' => $row['updated_by'] ?? null,
            'reason' => $row['reason'] ?? null];
    }

    private function bindingAdvisors(string $studentUid): array {
        $row = $this->readState()['bindings'][$studentUid] ?? null;
        if (!is_array($row)) return [];
        return array_values(array_filter($row['advisors'] ?? [], 'is_string'));
    }

    private function setBinding(array &$state, string $adminUid, string $studentUid, array $advisors, string $reason, string $action): void {
        $before = $state['bindings'][$studentUid]['advisors'] ?? [];
        if ($before === $advisors && $this->bindingCurrent($studentUid, $state['bindings'][$studentUid] ?? null)) return;
        $this->storeChangedBinding($state, $adminUid, $studentUid, is_array($before) ? $before : [], $advisors, $reason, $action);
    }

    private function storeChangedBinding(array &$state, string $adminUid, string $studentUid, array $before, array $after, string $reason, string $action): void {
        $beforeSnap = $this->snapshotList($before);
        $afterSnap = $this->snapshotList($after);
        $at = gmdate('Y-m-d\TH:i:s\Z');
        if ($after === []) {
            unset($state['bindings'][$studentUid]);
        } else {
            $stamps = [];
            foreach ($after as $advisorUid) if (is_string($advisorUid)) $stamps[$advisorUid] = $this->accountStamp($advisorUid);
            $state['bindings'][$studentUid] = ['advisors' => array_values($after), 'updated_at' => $at,
                'updated_by' => $adminUid, 'reason' => $reason,
                'student_stamp' => $this->accountStamp($studentUid), 'advisor_stamps' => $stamps];
        }
        $state['audit'][] = ['id' => bin2hex(random_bytes(8)), 'at' => $at, 'actor' => $adminUid,
            'action' => $action, 'student' => $this->snapshot($studentUid), 'reason' => $reason,
            'before' => $beforeSnap, 'after' => $afterSnap];
    }

    private function snapshotList(array $uids): array {
        $out = [];
        foreach ($uids as $uid) {
            if (is_string($uid) && $uid !== '') $out[] = $this->snapshot($uid);
        }
        return $out;
    }

    private function snapshot(string $uid): array {
        $p = $this->profile($uid);
        return ['uid' => $uid, 'name' => $p['name'], 'login' => $p['login'], 'named' => $p['named']];
    }

    private function brief(string $uid): array {
        $p = $this->profile($uid);
        return ['uid' => $uid, 'name' => $p['name'], 'login' => $p['login']];
    }

    private function validateAssignment(string $studentUid, array $advisorUids): array {
        if ($studentUid === '') throw new IdentityException('student_required', 'Student is required', 400);
        $student = $this->users->get($studentUid);
        if ($student === null || !$student->isEnabled()) throw new IdentityException('student_unavailable', 'Student account is missing or inactive', 422);
        if (!$this->inConfiguredGroup($studentUid, 'student_group', '/lab-students')) throw new IdentityException('student_not_student', 'Account is not in the trusted student group', 422);
        $seen = [];
        $out = [];
        foreach ($advisorUids as $advisorUid) {
            if (!is_string($advisorUid) || $advisorUid === '') throw new IdentityException('advisor_required', 'Advisor UID must be a non-empty string', 400);
            if (isset($seen[$advisorUid])) throw new IdentityException('duplicate_advisor', 'Duplicate advisor in assignment', 422);
            $seen[$advisorUid] = true;
            if ($advisorUid === $studentUid) throw new IdentityException('self_binding', 'A student cannot be their own advisor', 422);
            $advisor = $this->users->get($advisorUid);
            if ($advisor === null || !$advisor->isEnabled()) throw new IdentityException('advisor_unavailable', 'Advisor account is missing or inactive', 422);
            if (!$this->inConfiguredGroup($advisorUid, 'teacher_group', '/lab-teachers')) throw new IdentityException('advisor_not_teacher', 'Advisor is not in the trusted teacher group', 422);
            $out[] = $advisorUid;
        }
        return [$studentUid, $out];
    }

    private function preflightRows(array $rows): array {
        $out = [];
        $students = [];
        foreach ($rows as $index => $row) {
            if (!is_array($row)) throw new IdentityException('invalid_import_row', 'Import row must be an object', 400);
            $student = $row['student'] ?? $row['student_uid'] ?? null;
            $advisors = $row['advisors'] ?? null;
            if (!is_string($student) || !is_array($advisors)) throw new IdentityException('invalid_import_row', 'Import row needs student and advisors', 400);
            if (isset($students[$student])) throw new IdentityException('duplicate_import_student', 'Duplicate student in import batch', 409);
            $students[$student] = true;
            [$student, $advisors] = $this->validateAssignment($student, $advisors);
            $out[] = ['student' => $student, 'advisors' => $advisors, 'index' => (int)$index];
        }
        return $out;
    }

    private function requireAdmin(string $adminUid): void {
        if ($adminUid === '') throw new IdentityException('admin_required', 'Archive administrator is required', 403);
        $session = $this->sessionUid();
        if ($session !== null && $session !== $adminUid) throw new IdentityException('actor_mismatch', 'Actor must come from the server session', 403);
        $user = $this->users->get($adminUid);
        if ($user === null || !$user->isEnabled() || !$this->isAdmin($adminUid)) {
            throw new IdentityException('admin_required', 'Archive administrator role is required', 403);
        }
    }

    private function isAdmin(string $uid): bool {
        // Deliberately no default: lab-library-admins is the public library
        // role, not an archive/data-access role.
        $configured = trim((string)$this->config->getAppValue('lab_papers', 'admin_group', ''));
        if ($configured === '') return false;
        if ($this->groups->isInGroup($uid, $configured)) return true;
        return $configured[0] === '/' && $this->groups->isInGroup($uid, $this->gid($configured));
    }

    private function inConfiguredGroup(string $uid, string $key, string $defaultPath): bool {
        $configured = trim((string)$this->config->getAppValue('lab_papers', $key, ''));
        $gid = $configured !== '' ? $configured : $this->gid($defaultPath);
        if ($this->groups->isInGroup($uid, $gid)) return true;
        return $configured !== '' && $gid[0] === '/' && $this->groups->isInGroup($uid, $this->gid($gid));
    }

    private function gid(string $path): string {
        $provider = trim((string)$this->config->getAppValue('lab_papers', 'provider_id', ''));
        if ($provider === '') $provider = getenv('LAB_PAPERS_PROVIDER_ID') ?: '1';
        return hash('sha256', $provider . '_0_' . $path);
    }

    private function sessionUid(): ?string {
        try {
            $u = $this->session->getUser();
            return $u?->getUID();
        } catch (\Throwable) {
            return null;
        }
    }

    private function emptyProfile(string $uid): array {
        return ['uid' => $uid, 'name' => '', 'login' => '', 'named' => false,
            'student' => false, 'teacher' => false, 'admin' => false, 'active' => false];
    }

    private function reason(string $reason): string {
        $reason = trim($reason);
        if ($reason === '') throw new IdentityException('reason_required', 'A reason is required', 400);
        if (mb_strlen($reason) > self::MAX_REASON) throw new IdentityException('reason_too_long', 'Reason is too long', 400);
        return $reason;
    }

    private function limit(int $limit): int {
        if ($limit < 1 || $limit > self::MAX_PAGE) throw new IdentityException('invalid_limit', 'limit must be between 1 and 200', 400);
        return $limit;
    }

    private function encodeCursor(int $offset): string {
        return rtrim(strtr(base64_encode('o:' . $offset), '+/', '-_'), '=');
    }

    private function cursorOffset(string $cursor): int {
        if ($cursor === '') return 0;
        $raw = base64_decode(strtr($cursor, '-_', '+/'), true);
        if (!is_string($raw) || !preg_match('/^o:(\d+)$/', $raw, $m)) throw new IdentityException('invalid_cursor', 'Invalid page cursor', 400);
        return (int)$m[1];
    }

    /** First-login epoch detects a re-created account with the same login/UID.
     * A missing/zero value is unknown; an already-known stamp that changes
     * invalidates old relations rather than silently transferring them. */
    private function accountStamp(string $uid): int {
        $user = $this->users->get($uid);
        if ($user === null) return 0;
        return max(0, (int)$user->getFirstLogin());
    }

    private function bindingCurrent(string $studentUid, ?array $row): bool {
        if (!is_array($row)) return false;
        $studentStamp = (int)($row['student_stamp'] ?? 0);
        if ($studentStamp > 0 && $studentStamp !== $this->accountStamp($studentUid)) return false;
        $stamps = $row['advisor_stamps'] ?? [];
        if (!is_array($stamps)) return false;
        foreach (($row['advisors'] ?? []) as $advisorUid) {
            if (!is_string($advisorUid)) return false;
            $stored = (int)($stamps[$advisorUid] ?? 0);
            if ($stored > 0 && $stored !== $this->accountStamp($advisorUid)) return false;
        }
        return true;
    }

    /** Private, non-public application state; never under a mounted paper path. */
    private function stateRoot(): string {
        $base = rtrim((string)$this->config->getSystemValue('datadirectory', ''), '/');
        if ($base === '') throw new IdentityException('identity_storage_unavailable', 'Identity storage is unavailable', 503);
        $root = $base . '/lab_papers_identity';
        if (is_link($root)) throw new IdentityException('identity_storage_unavailable', 'Identity storage is not safe', 503);
        if (!is_dir($root) && !@mkdir($root, 0700, true) && !is_dir($root)) throw new IdentityException('identity_storage_unavailable', 'Identity storage is unavailable', 503);
        @chmod($root, 0700);
        return $root;
    }

    private function stateFile(): string { return $this->stateRoot() . '/state.json'; }

    private function readState(): array {
        $file = $this->stateFile();
        if (!file_exists($file)) return ['version' => self::STATE_VERSION, 'bindings' => [], 'audit' => []];
        if (is_link($file) || !is_file($file) || filesize($file) > 16 * 1024 * 1024) throw new IdentityException('identity_storage_invalid', 'Identity state is invalid', 503);
        $raw = file_get_contents($file);
        if ($raw === false) throw new IdentityException('identity_storage_unavailable', 'Identity state is unreadable', 503);
        $state = json_decode($raw, true);
        if (!is_array($state) || ($state['version'] ?? null) !== self::STATE_VERSION ||
            !isset($state['bindings'], $state['audit']) || !is_array($state['bindings']) || !is_array($state['audit'])) {
            throw new IdentityException('identity_storage_invalid', 'Identity state is invalid', 503);
        }
        return $state;
    }

    private function writeState(array $state): void {
        $dir = $this->stateRoot();
        $file = $dir . '/state.json';
        $tmp = $dir . '/.state-' . bin2hex(random_bytes(8)) . '.tmp';
        $raw = json_encode($state, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
        if (file_put_contents($tmp, $raw, LOCK_EX) === false) throw new IdentityException('identity_storage_unavailable', 'Identity state write failed', 503);
        @chmod($tmp, 0600);
        if (!@rename($tmp, $file)) { @unlink($tmp); throw new IdentityException('identity_storage_unavailable', 'Identity state rename failed', 503); }
    }

    private function withState(bool $write, callable $fn): mixed {
        $root = $this->stateRoot();
        $lock = @fopen($root . '/.lock', 'c');
        if ($lock === false || !flock($lock, $write ? LOCK_EX : LOCK_SH)) {
            if (is_resource($lock)) fclose($lock);
            throw new IdentityException('identity_storage_unavailable', 'Identity lock is unavailable', 503);
        }
        try {
            $state = $this->readState();
            $result = $fn($state);
            if ($write) $this->writeState($state);
            return $result;
        } finally {
            flock($lock, LOCK_UN);
            fclose($lock);
        }
    }
}
