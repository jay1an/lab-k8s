<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\Files\IRootFolder;
use OCP\IConfig;
use OCP\IRequest;
use OCP\IUserSession;

/** The same request, user and per-paper locks cover all four groups of routes. */
class V2Controller extends Controller
{
    use ReadsPapers;
    use ReviewsPapers;
    use ManagesMaterials;
    use ExportsPapers;

    private array $heldLocks = [];

    public function __construct(
        string $appName,
        IRequest $request,
        private IUserSession $users,
        private IConfig $config,
        private IRootFolder $rootFolder,
    ) {
        parent::__construct($appName, $request);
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

    private function v2On(): bool
    {
        return in_array(
            strtolower((string) $this->config->getAppValue('lab_papers', 'v2_enabled', 'false')),
            ['1', 'true', 'yes'],
            true
        );
    }

    private function directory(): ?object
    {
        if (!$this->v2On()) {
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

    private function root(): string
    {
        $r = trim((string) $this->config->getAppValue('lab_papers', 'v2_root', ''));
        if ($r === '') {
            $r = rtrim((string) $this->config->getSystemValue('datadirectory', ''), '/') . '/lab_papers/v2';
        }
        return rtrim($r, '/');
    }

    private function queueRoot(): string
    {
        $r = trim((string) $this->config->getAppValue('lab_papers', 'v2_queue_root', ''));
        if ($r === '') {
            $r = $this->root() . '/queue';
        }
        return rtrim($r, '/');
    }

    private function receiptRoot(): string
    {
        $r = trim((string) $this->config->getAppValue('lab_papers', 'v2_receipt_root', ''));
        if ($r === '') {
            $r = trim((string) $this->config->getAppValue('lab_papers', 'receipt_root', ''));
        }
        return rtrim($r, '/');
    }

    private function papersDir(): string
    {
        return $this->root() . '/papers';
    }

    private function filesDir(string $id): string
    {
        return $this->root() . '/files/' . $id;
    }

    private function load(string $id): ?array
    {
        if (!preg_match('/^[a-f0-9]{32}$/', $id)) {
            return null;
        }
        $x = json_decode((string) @file_get_contents($this->papersDir() . '/' . $id . '.json'), true);
        return is_array($x) ? $x : null;
    }

    private function savePaper(array $p): void
    {
        @mkdir($this->papersDir(), 0770, true);
        $f = $this->papersDir() . '/' . $p['id'] . '.json';
        $t = $f . '.tmp';
        $json = json_encode($p, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if (file_put_contents($t, $json, LOCK_EX) !== strlen($json) || !rename($t, $f)) {
            @unlink($t);
            throw new \RuntimeException('paper metadata write failed');
        }
    }

    private function all(): array
    {
        $out = [];
        foreach (glob($this->papersDir() . '/*.json') ?: [] as $f) {
            $x = json_decode((string) file_get_contents($f), true);
            if (is_array($x)) {
                $out[] = $x;
            }
        }
        return $out;
    }

    private function history(array &$p, string $action, string $reason = ''): void
    {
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
            $this->effectiveState($p),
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

    // Keep the handle for the request. Reload under this lock before comparing revisions.
    private function lockPaper(string $id): void
    {
        if (isset($this->heldLocks[$id])) {
            return;
        }
        $dir = $this->root() . '/locks';
        @mkdir($dir, 0770, true);
        $lf = @fopen($dir . '/' . $id . '.lock', 'c');
        if (!$lf) {
            throw new \RuntimeException('paper lock failed');
        }
        if (!flock($lf, LOCK_EX)) {
            throw new \RuntimeException('paper lock failed');
        }
        $this->heldLocks[$id] = $lf;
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

    private function normalizeAuthors($a): array
    {
        if (is_array($a)) {
            $out = [];
            foreach ($a as $v) {
                $t = trim((string) $v);
                if ($t !== '') {
                    $out[] = $t;
                }
            }
            return array_values($out);
        }
        $s = trim((string) $a);
        if ($s === '') {
            return [];
        }
        $parts = preg_split('/\s*[,，;；]\s*/u', $s);
        $out = [];
        foreach ($parts ?: [] as $v) {
            $t = trim((string) $v);
            if ($t !== '') {
                $out[] = $t;
            }
        }
        return $out;
    }

    private function advisorUidParam(array $params): string
    {
        $v = $params['advisorUid'] ?? $params['advisor'] ?? '';
        if (is_array($v)) {
            $v = $v['uid'] ?? '';
        }
        return trim((string) $v);
    }

    private function templateDirs(): array
    {
        $out = [];
        foreach (
            [
                '01-论文材料',
                '02-原始数据',
                '03-处理后数据',
                '04-实验代码',
                '05-模型与参数',
                '06-实验结果',
                '07-投稿与录用材料',
                '08-其他材料',
            ] as $d
        ) {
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
        $pat = ($kind === 'data') ? '/^\s*(数据|科研数据|data)\s*[:：]\s*(.+)$/iu' : '/^\s*(代码|实验代码|code)\s*[:：]\s*(.+)$/iu';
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
        $params = $this->request->getParams();
        $title = trim((string) ($params['title'] ?? ''));
        if ($title === '') {
            return $this->fail('validation_failed', '标题必填', 400);
        }
        $id = bin2hex(random_bytes(16));
        $now = gmdate('c');
        $advisor = null;
        $auid = $this->advisorUidParam($params);
        if ($auid !== '') {
            $ap = $this->profile($auid);
            $allowed = [];
            try {
                foreach ($this->directory()->advisors((string) $this->uid()) as $a) {
                    $allowed[] = (string) ($a['uid'] ?? '');
                }
            } catch (\Throwable) {
            }
            if (!$ap || empty($ap['teacher']) || !in_array($auid, $allowed, true)) {
                return $this->fail('advisor_required', '请选择已绑定的导师', 400);
            }
            $advisor = $ap;
        }
        $year = (int) ($params['year'] ?? date('Y'));
        $authors = $this->normalizeAuthors($params['authors'] ?? $params['authors[]'] ?? []);
        $p = [
            'id' => $id,
            'revision' => 1,
            'version' => 1,
            'number' => null,
            'year' => $year,
            'title' => $title,
            'authors' => $authors,
            'owner' => $prof,
            'advisor' => $advisor,
            'publicationStatus' => (string) ($params['publicationStatus'] ?? 'planned'),
            'publishedAt' => $params['publishedAt'] ?? null,
            'venue' => (string) ($params['venue'] ?? ''),
            'doi' => (string) ($params['doi'] ?? ''),
            'project' => (string) ($params['project'] ?? ''),
            'notes' => (string) ($params['notes'] ?? ''),
            'missingReasons' => is_array($params['missingReasons'] ?? null) ? array_values($params['missingReasons']) : [],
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

    private function ownerEdit(string $id, array $prof): array|JSONResponse
    {
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        $this->lockPaper($id);
        $p = $this->load($id);
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (
            ($p['owner']['uid'] ?? '') !== (string) $this->uid()
            || empty($prof['student'])
            || empty($prof['active'])
        ) {
            return $this->fail('forbidden', '只有本人可以编辑', 403);
        }
        return [$p, $prof];
    }

    private function checkRevision(array $p): bool
    {
        $r = (int) $this->request->getParam('revision', 0);
        return $r === (int) ($p['revision'] ?? 0);
    }

    #[NoAdminRequired]
    public function save(string $id): JSONResponse
    {
        $x = $this->ownerEdit($id, $this->profile((string) $this->uid()));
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
        $params = $this->request->getParams();
        foreach (
            [
                'title',
                'publicationStatus',
                'publishedAt',
                'venue',
                'doi',
                'project',
                'notes',
                'missingReasons',
                'year',
            ] as $k
        ) {
            if (array_key_exists($k, $params)) {
                $p[$k] = $params[$k];
            }
        }
        if (array_key_exists('authors', $params) || array_key_exists('authors[]', $params)) {
            $p['authors'] = $this->normalizeAuthors($params['authors'] ?? $params['authors[]'] ?? []);
        }
        $auid = $this->advisorUidParam($params);
        if ($auid !== '') {
            $ap = $this->profile($auid);
            $allowed = [];
            try {
                foreach ($this->directory()->advisors((string) $this->uid()) as $a) {
                    $allowed[] = (string) ($a['uid'] ?? '');
                }
            } catch (\Throwable) {
            }
            if (!$ap || empty($ap['teacher']) || !in_array($auid, $allowed, true)) {
                return $this->fail('advisor_required', '请选择已绑定的导师', 400);
            }
            $p['advisor'] = $ap;
        }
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
        $uid = $this->uid();
        if (!$uid) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile($uid);
        if (!$prof || empty($prof['active']) || empty($prof['student'])) {
            return $this->fail('forbidden', '只有当前有效学生本人可以撤回', 403);
        }
        $this->lockPaper($id);
        $p = $this->load($id);
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (($p['owner']['uid'] ?? '') !== $uid) {
            return $this->fail('forbidden', '只有论文本人可以撤回', 403);
        }
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        if ($this->effectiveState($p) !== 'review') {
            return $this->fail('state_conflict', '只有待审核论文可以撤回', 409);
        }
        $p['state'] = 'draft';
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'withdraw');
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof));
    }

    #[NoAdminRequired]
    public function submit(string $id): JSONResponse
    {
        $x = $this->ownerEdit($id, $this->profile((string) $this->uid()));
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
        $ownerNow = $this->profile((string) ($p['owner']['uid'] ?? ''));
        $advisorNow = $this->profile((string) ($p['advisor']['uid'] ?? ''));
        if (
            !$ownerNow
            || empty($ownerNow['active'])
            || empty($ownerNow['student'])
            || empty($ownerNow['named'])
        ) {
            return $this->fail('names_required', '提交人当前身份或姓名不完整', 400);
        }
        if (
            !$advisorNow
            || empty($advisorNow['active'])
            || empty($advisorNow['teacher'])
            || empty($advisorNow['named'])
        ) {
            return $this->fail('advisor_required', '导师当前身份或姓名不完整', 400);
        }
        $allowed = [];
        try {
            foreach ($this->directory()->advisors((string) $this->uid()) as $a) {
                $allowed[] = (string) ($a['uid'] ?? '');
            }
        } catch (\Throwable) {
        }
        if (
            ($p['advisor']['uid'] ?? '') !== $advisorNow['uid']
            || !in_array((string) $advisorNow['uid'], $allowed, true)
        ) {
            return $this->fail('advisor_required', '导师绑定已失效', 400);
        }
        $p['owner'] = $ownerNow;
        $p['advisor'] = $advisorNow;
        if (trim((string) ($p['title'] ?? '')) === '' || empty($p['authors'])) {
            return $this->fail('validation_failed', '标题和作者必填', 400);
        }
        if (($p['publicationStatus'] ?? '') === 'published') {
            $dt = isset($p['publishedAt']) ? \DateTimeImmutable::createFromFormat('Y-m-d', (string) $p['publishedAt']) : false;
            if ($dt === false || $dt->format('Y-m-d') !== (string) $p['publishedAt']) {
                return $this->fail('published_at_required', '已发表论文必须填写有效发表日期', 400);
            }
        }
        $hasMaterial = false;
        $hasData = false;
        $hasCode = false;
        foreach ($p['files'] ?? [] as $f) {
            if (!($f['isDir'] ?? false)) {
                $path = (string) ($f['path'] ?? '');
                if (str_starts_with($path, '01-论文材料')) {
                    $hasMaterial = true;
                }
                if (str_starts_with($path, '02-原始数据')) {
                    $hasData = true;
                }
                if (str_starts_with($path, '04-实验代码')) {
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
        foreach (glob($this->root() . '/uploads/*.json') ?: [] as $uf) {
            $u = json_decode((string) @file_get_contents($uf), true);
            if (
                is_array($u)
                && ($u['paperId'] ?? '') === $id
                && (int) ($u['version'] ?? 0) === (int) $p['version']
            ) {
                return $this->fail('upload_incomplete', '仍有未完成或校验失败的上传', 409);
            }
        }
        $p['revision'] = (int) $p['revision'] + 1;
        $p['state'] = 'review';
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'submit');
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof));
    }
}
