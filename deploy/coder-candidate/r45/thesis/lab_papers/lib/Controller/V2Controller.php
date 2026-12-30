<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\ArchiveState;
use OCA\LabPapers\Workflow\GraduationGate;
use OCA\LabPapers\Workflow\MaterialPaths;
use OCA\LabPapers\Workflow\PaperMetadata;
use OCA\LabPapers\Workflow\RecordFile;
use OCA\LabPapers\Workflow\VersionSnapshot;
use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\Files\IRootFolder;
use OCP\IConfig;
use OCP\IRequest;
use OCP\IUserSession;

/** The same request, user and per-paper locks cover the related groups of routes. */
class V2Controller extends Controller
{
    use ReadsPapers;
    use ReviewsPapers;
    use ManagesMaterials;
    use ManagesUploads;
    use ExportsPapers;

    private ArchiveState $archive;
    private array $heldLocks = [];

    public function __construct(
        string $appName,
        IRequest $request,
        private IUserSession $users,
        private IConfig $config,
        private IRootFolder $rootFolder,
    ) {
        parent::__construct($appName, $request);
        $this->archive = new ArchiveState($config);
    }

    private function ok($data, int $status = 200): JSONResponse
    {
        return new JSONResponse(['data' => $data], $status);
    }

    private function fail(string $code, string $msg, int $status = 400): JSONResponse
    {
        return new JSONResponse(['error' => ['code' => $code, 'message' => $msg]], $status);
    }

    private function uid(): ?string
    {
        $u = $this->users->getUser();
        return $u?->getUID();
    }

    private function directory(): ?object
    {
        if (!$this->archive->v2On()) {
            return null;
        }
        $class = 'OCA\LabPapers\Identity\Directory';
        if (!class_exists($class)) {
            return null;
        }
        try {
            return \OC::$server->query($class);
        } catch (\Throwable) {
            return null;
        }
    }

    private function profile(string $uid): ?array
    {
        $d = $this->directory();
        if (!$d) {
            return null;
        }
        try {
            $p = $d->profile($uid);
            return is_array($p) ? $p : null;
        } catch (\Throwable) {
            return null;
        }
    }

    private function filesDir(string $id): string
    {
        return $this->archive->root() . '/files/' . $id;
    }

    private function load(string $id): ?array
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id)) {
            return null;
        }
        $x = json_decode((string) @file_get_contents($this->archive->papersDir() . '/' . $id . '.json'), true);
        return is_array($x) && ($x['id'] ?? null) === $id ? $x : null;
    }

    private function savePaper(array $p): void
    {
        @mkdir($this->archive->papersDir(), 0770, true);
        $f = $this->archive->papersDir() . '/' . $p['id'] . '.json';
        RecordFile::write($f, json_encode($p, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    }

    private function operationId(): ?string
    {
        $value = (string) $this->request->getHeader('X-Lab-Paper-Operation');
        return preg_match('/^[0-9a-f]{32}$/D', $value) ? $value : null;
    }

    private function history(array &$p, string $action, string $reason = ''): void
    {
        // A lost HTTP response must not make a client replay an approval. Keep
        // only the most recent decision in the same atomic write as the event.
        if (in_array($action, ['return', 'approve', 'retry', 'withdraw', 'finish', 'submit', 'revise', 'reassign'], true)) {
            unset($p['lastDecision']);
            $operation = $this->operationId();
            if ($operation !== null) {
                $p['lastDecision'] = ['operation' => $operation, 'actor' => $this->uid(), 'action' => $action];
            }
        }
        $p['history'][] = [
            'at' => gmdate('c'),
            'actor' => $this->profile((string) $this->uid()) ?? ['uid' => $this->uid()],
            'action' => $action,
            'reason' => $reason,
            'version' => $p['version'] ?? 1,
            'revision' => $p['revision'] ?? 1,
        ];
    }

    private function active(array $prof): bool
    {
        return !empty($prof['active']);
    }

    private function hasAccess(array $p, string $uid, array $prof): bool
    {
        if (!$this->active($prof)) {
            return false;
        }
        if (($p['owner']['uid'] ?? '') === $uid) {
            return !empty($prof['student']);
        }
        if (!empty($prof['admin'])) {
            return true;
        }
        if (empty($prof['teacher']) || ($p['advisor']['uid'] ?? '') !== $uid) {
            return false;
        }
        $d = $this->directory();
        if (!$d) {
            return false;
        }
        try {
            if (!$d->canReview($uid, (string) ($p['owner']['uid'] ?? ''), (string) ($p['advisor']['uid'] ?? ''))) {
                return false;
            }
        } catch (\Throwable) {
            return false;
        }
        return in_array(
            $this->archive->effectiveState($p),
            [
                'review',
                'failed',
                'queued',
                'archived',
            ],
            true
        );
    }

    private function reviewAccess(array $p, string $uid, array $prof): bool
    {
        if (!$this->active($prof) || ($p['owner']['uid'] ?? '') === $uid) {
            return false;
        }
        if (!empty($prof['admin'])) {
            return true;
        }
        if (empty($prof['teacher'])) {
            return false;
        }
        if (($p['advisor']['uid'] ?? '') !== $uid) {
            return false;
        }
        $d = $this->directory();
        if (!$d) {
            return false;
        }
        try {
            return (bool) $d->canReview($uid, (string) ($p['owner']['uid'] ?? ''), (string) ($p['advisor']['uid'] ?? ''));
        } catch (\Throwable) {
            return false;
        }
    }

    /** Validate the key before opening a lock, then reload under that lock. */
    private function lockedPaper(string $id): array|JSONResponse
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id)) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (!isset($this->heldLocks[$id])) {
            $dir = $this->archive->root() . '/locks';
            @mkdir($dir, 0770, true);
            $lock = @fopen($dir . '/' . $id . '.lock', 'c');
            if (!$lock || !flock($lock, LOCK_EX)) {
                return $this->fail('busy', '暂时无法锁定论文，请稍后重试。', 503);
            }
            $this->heldLocks[$id] = $lock;
        }
        return $this->load($id) ?? $this->fail('not_found', '论文不存在', 404);
    }

    private function revisionPending(array $paper): bool
    {
        // An archived version already disallows edits. Returned papers must
        // also stop accepting edits after their snapshot has been published.
        return $paper['state'] === 'returned'
            && (new VersionSnapshot($this->archive, $paper['id'], $paper['version']))->exists();
    }

    private function pendingRevisionResponse(): JSONResponse
    {
        return $this->fail('revision_pending', '上次修订尚未完成，请刷新后继续创建新版本。', 409);
    }

    private function matchesNumber(mixed $request, int $expected): bool
    {
        return $request === $expected || $request === (string) $expected;
    }

    private function removeTree(string $path): void
    {
        if (is_link($path) || is_file($path)) {
            @unlink($path);
            return;
        }
        if (!is_dir($path)) {
            return;
        }
        foreach (scandir($path) ?: [] as $n) {
            if ($n !== '.' && $n !== '..') {
                $this->removeTree($path . '/' . $n);
            }
        }
        @rmdir($path);
    }

    private function assignedAdvisor(string $uid): bool
    {
        try {
            foreach ($this->directory()->advisors((string) $this->uid()) as $advisor) {
                if (($advisor['uid'] ?? '') === $uid) {
                    return true;
                }
            }
        } catch (\Throwable) {
            // A failed directory lookup cannot authorize a new assignment.
        }
        return false;
    }

    private function draftFields(array $previous = []): array|JSONResponse
    {
        $params = $this->request->getParams();
        try {
            $fields = PaperMetadata::draft($params, $previous);
        } catch (\InvalidArgumentException $error) {
            return $this->fail('validation_failed', $error->getMessage(), 400);
        }

        $uid = $params['advisorUid'] ?? $params['advisor'] ?? '';
        if (is_array($uid)) {
            $uid = $uid['uid'] ?? null;
        }
        if (!is_string($uid)) {
            return $this->fail('advisor_required', '请选择已绑定的导师', 400);
        }
        $uid = trim($uid);
        if ($uid === '') {
            $fields['advisor'] = $previous['advisor'] ?? null;
            return $fields;
        }
        $advisor = $this->profile($uid);
        if (empty($advisor['teacher']) || !$this->assignedAdvisor($uid)) {
            return $this->fail('advisor_required', '请选择已绑定的导师', 400);
        }
        $fields['advisor'] = $advisor;
        return $fields;
    }

    private function templateDirs(): array
    {
        $out = [];
        foreach (PaperMetadata::FOLDERS as $d) {
            $out[] = [
                'fileId' => bin2hex(random_bytes(8)),
                'path' => $d,
                'size' => 0,
                'sha256' => '',
                'isDir' => true,
            ];
        }
        return $out;
    }

    private function hasSpecificReason(array $reasons, string $kind): bool
    {
        $pat = ($kind === 'data') ? '/^\s*(数据|科研数据|data)\s*[:：]\s*(.+)$/isu' : '/^\s*(代码|实验代码|code)\s*[:：]\s*(.+)$/isu';
        foreach ($reasons as $v) {
            $s = trim(is_array($v) ? (string) ($v['reason'] ?? '') : (string) $v);
            if (!preg_match($pat, $s, $m)) {
                continue;
            }
            $why = trim((string) $m[2]);
            if (mb_strlen($why) < 2) {
                continue;
            }
            if (
                in_array(
                    strtolower($why),
                    [
                        '不适用',
                        '无',
                        '没有',
                        'none',
                        'n/a',
                        'na',
                        '不采集',
                    ],
                    true
                )
            ) {
                continue;
            }
            return true;
        }
        return false;
    }

    #[NoAdminRequired]
    public function createPaper(): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['student'])) {
            return $this->fail('forbidden', '只有学生可以创建论文', 403);
        }
        $fields = $this->draftFields();
        if ($fields instanceof JSONResponse) {
            return $fields;
        }
        $now = gmdate('c');
        $p = [
            ...$fields,
            'id' => bin2hex(random_bytes(16)),
            'revision' => 1,
            'version' => 1,
            'number' => null,
            'owner' => $prof,
            'state' => 'draft',
            'files' => $this->templateDirs(),
            'history' => [],
            'createdAt' => $now,
            'updatedAt' => $now,
            'backupStatus' => 'unverified',
        ];
        $this->history($p, 'create');
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof), 201);
    }

    private function ownerEdit(string $id, bool $resume = false): array|JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        $p = $this->lockedPaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        if (
            ($p['owner']['uid'] ?? '') !== (string) $this->uid()
            || empty($prof['student'])
            || empty($prof['active'])
        ) {
            return $this->fail('forbidden', '只有本人可以编辑', 403);
        }
        if (!$resume && $this->revisionPending($p)) {
            return $this->pendingRevisionResponse();
        }
        return [$p, $prof];
    }

    private function checkRevision(array $p): bool
    {
        return $this->matchesNumber($this->request->getParam('revision'), $p['revision']);
    }

    #[NoAdminRequired]
    public function save(string $id): JSONResponse
    {
        $x = $this->ownerEdit($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        if (!in_array($p['state'] ?? 'draft', ['draft', 'returned'], true)) {
            return $this->fail('state_conflict', '当前状态不可编辑', 409);
        }
        $fields = $this->draftFields($p);
        if ($fields instanceof JSONResponse) {
            return $fields;
        }
        $p = array_replace($p, $fields);
        unset($p['year']); // A pre-existing client-supplied year is never authoritative.
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'save');
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof));
    }

    // An approval may race this request. Check revision and state again under the same lock.
    #[NoAdminRequired]
    public function withdraw(string $id): JSONResponse
    {
        $x = $this->ownerEdit($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        // Keep the existing route and its default semantics for already open clients.
        $intent = $this->request->getParam('intent', 'withdraw');
        $expected = match ($intent) {
            'withdraw' => 'review',
            'finish' => 'returned',
            default => null,
        };
        if (!$expected || $this->archive->effectiveState($p) !== $expected) {
            return $this->fail('state_conflict', '当前状态已变化，请刷新后核对。', 409);
        }
        if ($intent === 'finish') {
            if (!$this->matchesNumber($this->request->getParam('version'), $p['version'])) {
                return $this->fail('conflict', '请确认要结束的送审版本。', 409);
            }
            if ($this->uploads($p)->hasPending()) {
                return $this->fail('upload_incomplete', '请先续传或放弃未完成的文件，再结束送审。', 409);
            }
            unset($p['reviewBaseline']);
        }
        $p['state'] = 'draft';
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, $intent);
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof));
    }

    #[NoAdminRequired]
    public function submit(string $id): JSONResponse
    {
        $x = $this->ownerEdit($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        if (!in_array($p['state'] ?? 'draft', ['draft', 'returned'], true)) {
            return $this->fail('state_conflict', '当前状态不可提交', 409);
        }
        // Keep the per-owner lock through savePaper. No new review can slip
        // between the operator's inventory and its retirement reservation.
        $gate = new GraduationGate($this->archive, (string) $this->uid());
        if ($gate->reserved()) {
            return $this->fail('graduation_pending', '正在办理毕业停用，暂时无法送审。草稿已保留。', 409);
        }
        $ownerNow = $this->profile((string) ($p['owner']['uid'] ?? ''));
        $advisorNow = $this->profile((string) ($p['advisor']['uid'] ?? ''));
        if (
            !$ownerNow
            || empty($ownerNow['active'])
            || empty($ownerNow['student'])
            || empty($ownerNow['named'])
        ) {
            return $this->fail('names_required', '请联系管理员补录你的姓名，重新登录网盘后再送审。', 400);
        }
        if (
            !$advisorNow
            || empty($advisorNow['active'])
            || empty($advisorNow['teacher'])
            || empty($advisorNow['named'])
        ) {
            return $this->fail('advisor_required', '请核对导师是否已绑定并补全姓名。', 400);
        }
        if (
            ($p['advisor']['uid'] ?? '') !== $advisorNow['uid']
            || !$this->assignedAdvisor($advisorNow['uid'])
        ) {
            return $this->fail('advisor_required', '导师绑定已失效', 400);
        }
        $p['owner'] = $ownerNow;
        $p['advisor'] = $advisorNow;
        if (($issue = PaperMetadata::submissionIssue($p)) !== null) {
            return $this->fail($issue['code'], $issue['message'], 400);
        }
        if (($issue = MaterialPaths::issue($p['files'])) !== null) {
            return $this->fail('file_invalid', $issue, 409);
        }
        $hasMaterial = false;
        $hasData = false;
        $hasCode = false;
        foreach ($p['files'] ?? [] as $f) {
            if (!($f['isDir'] ?? false)) {
                $path = (string) ($f['path'] ?? '');
                if (str_starts_with($path, '01-论文材料/')) {
                    $hasMaterial = true;
                }
                if (str_starts_with($path, '02-原始数据/')) {
                    $hasData = true;
                }
                if (str_starts_with($path, '04-实验代码/')) {
                    $hasCode = true;
                }
            }
        }
        if (!$hasMaterial) {
            return $this->fail('material_required', '至少需要一份论文材料', 400);
        }
        $mr = is_array($p['missingReasons'] ?? null) ? $p['missingReasons'] : [];
        if (!$hasData && !$this->hasSpecificReason($mr, 'data')) {
            return $this->fail('missing_reasons_required', '缺少科研数据须说明原因', 400);
        }
        if (!$hasCode && !$this->hasSpecificReason($mr, 'code')) {
            return $this->fail('missing_reasons_required', '缺少实验代码须说明原因', 400);
        }
        if ($this->uploads($p)->hasPending()) {
            return $this->fail('upload_incomplete', '请先续传或放弃未完成的文件', 409);
        }
        $p['revision'] = (int) $p['revision'] + 1;
        $p['state'] = 'review';
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'submit');
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof));
    }
}
