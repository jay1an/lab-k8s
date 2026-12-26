<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Identity\Directory;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;

/** Advisor assignments, review decisions and the handoff to the archive receiver. */
trait ReviewsPapers
{
    private function canReturnToOwner(array $paper): bool
    {
        $owner = $this->profile((string) ($paper['owner']['uid'] ?? ''));
        return !empty($owner['active']) && !empty($owner['student']);
    }

    // Keep these fields consistent with person() in the independent NAS receiver.
    // The owner and advisor are the submission snapshots, not today's directory.
    private function approvalIssue(array $paper, array $reviewer): ?string
    {
        foreach ([$reviewer, $paper['owner'] ?? [], $paper['advisor'] ?? []] as $index => $person) {
            $uid = $person['uid'] ?? '';
            if (
                !is_string($uid) || !preg_match('/^[A-Za-z0-9][A-Za-z0-9._@-]{0,127}$/D', $uid)
                || !is_string($person['name'] ?? null) || !Directory::isPersonalName($person['name'])
                || !is_string($person['login'] ?? null) || !preg_match('/\S/u', $person['login'])
                || ($index === 0 && empty($reviewer['named']))
            ) {
                return $index === 0
                    ? '请先在统一账号中补全审核人姓名，重新登录网盘后再审核。'
                    : '送审时的学生或导师信息不完整，请核对后再送审。';
            }
        }
        return null;
    }

    // Approval and return must both refer to the revision the advisor reviewed.
    private function reviewerAction(string $id, string $action): JSONResponse
    {
        $prof = $this->profile((string) $this->uid());
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        $this->lockPaper($id);
        $p = $this->load($id);
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        if (
            !$this->reviewAccess($p, (string) $this->uid(), $prof)
            || ($p['owner']['uid'] ?? '') === (string) $this->uid()
        ) {
            return $this->fail('forbidden', '无权审核该论文', 403);
        }
        ['state' => $eff, 'failure' => $failure] = $this->archive->resolve($p);
        if ($action === 'approve' && $eff === 'archived') {
            return $this->ok($this->dto($p, $prof));
        }
        if ($action === 'approve' && $eff === 'queued') {
            return $this->ok($this->dto($p, $prof));
        }
        if ($eff === 'failed') {
            if (($failure['code'] ?? '') === 'invalid_manifest') {
                return $this->fail('invalid_manifest', '归档清单校验失败，请管理员核对原始记录。', 409);
            }
            if ($action === 'approve') {
                $p['archiveRetryAt'] = gmdate('c');
                $p['updatedAt'] = gmdate('c');
                $this->history($p, 'retry');
                $this->savePaper($p);
                return $this->ok($this->dto($p, $prof));
            }
            return $this->fail('state_conflict', '归档失败，当前不可退回', 409);
        }
        if ($eff !== 'review') {
            return $this->fail('state_conflict', '当前状态不可审核', 409);
        }
        if ($action === 'return') {
            if (!$this->canReturnToOwner($p)) {
                return $this->fail('owner_inactive', '学生账号已停用或无法确认，无法退回补交。', 409);
            }
            $reason = trim((string) $this->request->getParam('reason', ''));
            if ($reason === '') {
                return $this->fail('reason_required', '退回必须填写意见', 400);
            }
            $p['state'] = 'returned';
            $p['revision'] = (int) $p['revision'] + 1;
            $p['updatedAt'] = gmdate('c');
            $p['notifications'][] = [
                'at' => gmdate('c'),
                'to' => (string) ($p['owner']['uid'] ?? ''),
                'type' => 'returned',
                'message' => $reason,
                'paperId' => $p['id'],
                'version' => $p['version'],
            ];
            $this->history($p, 'return', $reason);
            $this->savePaper($p);
            return $this->ok($this->dto($p, $prof));
        }
        return $this->approvePaper($p, $prof);
    }

    #[NoAdminRequired]
    public function returnPaper(string $id): JSONResponse
    {
        return $this->reviewerAction($id, 'return');
    }

    #[NoAdminRequired]
    public function approve(string $id): JSONResponse
    {
        return $this->reviewerAction($id, 'approve');
    }

    private function approvePaper(array $p, array $prof): JSONResponse
    {
        $issue = $this->approvalIssue($p, $prof);
        if ($issue !== null) {
            return $this->fail('names_required', $issue, 409);
        }
        $p['number'] = $p['number'] ?? null;
        $year = (int) (new \DateTimeImmutable('now', new \DateTimeZone('Asia/Singapore')))->format('Y');
        $seqFile = $this->archive->root() . '/sequences/' . $year . '.json';
        @mkdir(dirname($seqFile), 0770, true);
        $lf = fopen($this->archive->root() . '/sequences/.lock', 'c');
        if (!$lf || !flock($lf, LOCK_EX)) {
            return $this->fail('queue_failed', '编号分配失败，请重试', 503);
        }
        try {
            if (empty($p['number'])) {
                $seq = (int) (json_decode((string) @file_get_contents($seqFile), true)['next'] ?? 1);
                $p['number'] = sprintf('LAB-%d-%04d', $year, $seq);
                if (($p['archiveYear'] ?? null) === null) {
                    $p['archiveYear'] = $year;
                }
                if (file_put_contents($seqFile, json_encode(['next' => $seq + 1]), LOCK_EX) === false) {
                    return $this->fail('queue_failed', '编号保存失败，请重试', 503);
                }
            } else {
                $year = (int) ($p['archiveYear'] ?? $year);
            }
            $manifest = [
                'schema' => 2,
                'paperId' => $p['id'],
                'version' => (int) $p['version'],
                'number' => $p['number'],
                'archiveYear' => $year,
                'owner' => $p['owner'],
                'advisor' => $p['advisor'],
                'approvedBy' => $prof,
                'approvedAt' => gmdate('c'),
                'metadata' => [
                    'title' => $p['title'] ?? '',
                    'authors' => $p['authors'] ?? [],
                    'publicationStatus' => $p['publicationStatus'] ?? 'planned',
                    'publishedAt' => $p['publishedAt'] ?? null,
                    'venue' => $p['venue'] ?? '',
                    'doi' => $p['doi'] ?? '',
                    'project' => $p['project'] ?? '',
                    'notes' => $p['notes'] ?? '',
                    'missingReasons' => $p['missingReasons'] ?? [],
                ],
                'files' => [],
            ];
            $queue = $this->archive->queueRoot() . '/' . $p['id'] . '/v' . $p['version'];
            @mkdir(dirname($queue), 0770, true);
            $tmp = $this->archive->queueRoot() . '/.incoming-' . $p['id'] . '-v' . $p['version'] . '-' . bin2hex(random_bytes(4));
            @mkdir($tmp . '/files', 0770, true);
            foreach ($p['files'] ?? [] as $f) {
                if ($f['isDir'] ?? false) {
                    continue;
                }
                $rel = (string) $f['path'];
                if ($rel === '' || str_contains($rel, '..') || str_starts_with($rel, '/')) {
                    $this->removeTree($tmp);
                    return $this->fail('file_invalid', '文件路径无效', 409);
                }
                $src = $this->filesDir($p['id']) . '/' . $f['fileId'];
                if (!is_file($src) || hash_file('sha256', $src) !== ($f['sha256'] ?? '')) {
                    $this->removeTree($tmp);
                    return $this->fail('file_changed', '文件在审核期间发生变化，请重新提交', 409);
                }
                $dst = $tmp . '/files/' . $rel;
                @mkdir(dirname($dst), 0770, true);
                if (!copy($src, $dst) || hash_file('sha256', $dst) !== $f['sha256']) {
                    $this->removeTree($tmp);
                    return $this->fail('queue_failed', '归档暂存失败，请重试', 503);
                }
                $manifest['files'][] = [
                    'path' => $rel,
                    'size' => (int) filesize($dst),
                    'sha256' => $f['sha256'],
                ];
            }
            if (empty($manifest['files'])) {
                $this->removeTree($tmp);
                return $this->fail('material_required', '没有可归档文件', 400);
            }
            $json = json_encode($manifest, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            if ($json === false) {
                $this->removeTree($tmp);
                return $this->fail('queue_failed', '清单生成失败', 503);
            }
            if (file_put_contents($tmp . '/manifest.json', $json, LOCK_EX) !== strlen($json)) {
                $this->removeTree($tmp);
                return $this->fail('queue_failed', '清单写入失败', 503);
            }
            $hash = hash('sha256', $json);
            $p['manifestSha256'] = $hash;
            $p['manifestFileCount'] = count($manifest['files']);
            $p['manifestTotalBytes'] = array_sum(array_map(fn($f) => (int) ($f['size'] ?? 0), $manifest['files']));
            if (file_put_contents($tmp . '/READY', $hash . "\n", LOCK_EX) !== strlen($hash) + 1) {
                $this->removeTree($tmp);
                return $this->fail('queue_failed', 'READY 写入失败', 503);
            }
            if (is_dir($queue)) {
                $existing = @file_get_contents($queue . '/manifest.json');
                if ($existing !== $json) {
                    $this->removeTree($tmp);
                    return $this->fail(
                        'queue_conflict',
                        '队列中已有不同批次，保留原件，请核对后重试',
                        409
                    );
                }
                $this->removeTree($tmp);
            } else {
                if (!@rename($tmp, $queue)) {
                    $this->removeTree($tmp);
                    return $this->fail('queue_failed', '队列发布失败，请重试', 503);
                }
            }
            $p['state'] = 'queued';
            $p['archiveRetryAt'] = gmdate('c');
            $p['revision'] = (int) $p['revision'] + 1;
            $p['updatedAt'] = gmdate('c');
            $this->history($p, 'approve');
            $this->savePaper($p);
            return $this->ok($this->dto($p, $prof));
        } finally {
            flock($lf, LOCK_UN);
            fclose($lf);
        }
    }

    // A revision needs a complete, independent copy of the previous version.
    // Publish only a verified snapshot. Older exports use this same layout.
    private function snapshotVersion(array $paper, string $destination): void
    {
        $stage = $destination . '.tmp-' . bin2hex(random_bytes(8));
        if (file_exists($destination) || !mkdir($stage, 0770, true)) {
            throw new \RuntimeException('cannot prepare version directory');
        }
        try {
            foreach ($paper['files'] ?? [] as $entry) {
                if ($entry['isDir'] ?? false) {
                    continue;
                }
                $name = (string) $entry['path'];
                if ($name === 'snapshot.json' || $this->cleanPath($name) !== $name) {
                    throw new \RuntimeException('invalid version path');
                }
                $source = $this->filesDir($paper['id']) . '/' . $entry['fileId'];
                $target = $stage . '/' . $name;
                if (!is_dir(dirname($target)) && !mkdir(dirname($target), 0770, true)) {
                    throw new \RuntimeException('cannot prepare material directory');
                }
                if (
                    !is_file($source) || file_exists($target) || !copy($source, $target)
                    || hash_file('sha256', $target) !== ($entry['sha256'] ?? '')
                ) {
                    throw new \RuntimeException('incomplete version material');
                }
            }
            $json = json_encode($paper, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
            if (file_put_contents($stage . '/snapshot.json', $json) !== strlen($json) || !rename($stage, $destination)) {
                throw new \RuntimeException('cannot publish version');
            }
        } finally {
            $this->removeTree($stage);
        }
    }

    #[NoAdminRequired]
    public function revise(string $id): JSONResponse
    {
        $x = $this->ownerEdit($id, $this->profile((string) $this->uid()));
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        $stateNow = $this->archive->effectiveState($p);
        $isArchived = $stateNow === 'archived';
        if (!($stateNow === 'returned' || $isArchived)) {
            return $this->fail('state_conflict', '只有退回或已归档论文可修订', 409);
        }
        if ($this->uploads($p)->hasPending()) {
            return $this->fail('upload_incomplete', '请先续传或放弃未完成的文件', 409);
        }
        $old = $p['version'];
        $p['versions'][] = [
            'version' => $old,
            'number' => $p['number'] ?? null,
            'archiveYear' => $p['archiveYear'] ?? null,
            'state' => $stateNow,
            'revisedAt' => gmdate('c'),
            'files' => $p['files'] ?? [],
        ];
        $snapshot = $this->archive->root() . '/versions/' . $p['id'] . '/v' . $old;
        try {
            $this->snapshotVersion($p, $snapshot);
        } catch (\Throwable) {
            return $this->fail('snapshot_failed', '原版本材料未能完整保存，请稍后重试', 503);
        }
        try {
            $p['version'] = (int) $p['version'] + 1;
            $p['revision'] = (int) $p['revision'] + 1;
            $p['state'] = 'draft';
            $p['updatedAt'] = gmdate('c');
            $this->history($p, 'revise');
            $this->savePaper($p);
        } catch (\Throwable) {
            // The live record still names the old version. Only remove our own copy.
            $this->removeTree($snapshot);
            return $this->fail('revision_failed', '未能创建新版本，原版本已保留', 503);
        }
        return $this->ok($this->dto($p, $prof));
    }

    #[NoAdminRequired]
    public function reassign(string $id): JSONResponse
    {
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['admin']) || empty($prof['active'])) {
            return $this->fail('forbidden', '只有管理员可以改派', 403);
        }
        $this->lockPaper($id);
        $p = $this->load($id);
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (!$this->checkRevision($p)) {
            return $this->fail('conflict', '版本已变化，请刷新', 409);
        }
        if (in_array($this->archive->effectiveState($p), ['queued', 'failed', 'archived'], true)) {
            return $this->fail('state_conflict', '已归档或其审核版本不可改派', 409);
        }
        $reason = trim((string) $this->request->getParam('reason', ''));
        if ($reason === '') {
            return $this->fail('reason_required', '改派必须填写原因', 400);
        }
        $auid = trim((string) $this->request->getParam('advisorUid', ''));
        $advisor = $this->profile($auid);
        if (
            !$advisor
            || empty($advisor['teacher'])
            || empty($advisor['named'])
            || empty($advisor['active'])
            || $auid === (string) $this->uid()
        ) {
            return $this->fail('advisor_required', '请指定有效导师', 400);
        }
        $d = $this->directory();
        if (!$d || !method_exists($d, 'canAssignAdvisor')) {
            return $this->fail('directory_unavailable', '导师授权服务不可用', 503);
        }
        try {
            if (!$d->canAssignAdvisor((string) $this->uid(), (string) ($p['owner']['uid'] ?? ''), $auid)) {
                return $this->fail('advisor_unbound', '该导师未绑定或已停用，请先维护师生关系', 409);
            }
        } catch (\Throwable) {
            return $this->fail('advisor_unbound', '导师授权检查失败', 409);
        }
        $p['advisor'] = $advisor;
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'reassign', $reason);
        $this->savePaper($p);
        return $this->ok($this->dto($p, $prof));
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function directoryList(): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['admin'])) {
            return $this->fail('forbidden', '只有管理员可以查看目录', 403);
        }
        $d = $this->directory();
        $limit = (int) $this->request->getParam('limit', 50);
        $cursor = (string) $this->request->getParam('cursor', '');
        $query = trim((string) $this->request->getParam('query', ''));
        if (method_exists($d, 'directoryPage')) {
            try {
                $res = $d->directoryPage((string) $this->uid(), $limit, $cursor, $query);
                return $this->ok($res);
            } catch (\Throwable) {
            }
        }
        if (method_exists($d, 'people')) {
            try {
                $res = $d->people((string) $this->uid(), $limit, $cursor, $query);
                if (is_array($res) && isset($res['items'])) {
                    return $this->ok($res);
                }
                if (is_array($res)) {
                    $items = [];
                    foreach ($res as $p) {
                        if (is_array($p) && isset($p['uid'])) {
                            $prof = $this->profile((string) $p['uid']) ?? $p;
                            $advs = [];
                            try {
                                $advs = $d->advisors((string) $p['uid']);
                            } catch (\Throwable) {
                            }
                            $items[] = array_merge($prof, ['advisors' => $advs]);
                        }
                    }
                    return $this->ok(['items' => $items, 'total' => count($items), 'nextCursor' => null]);
                }
            } catch (\Throwable) {
            }
        }
        $items = [];
        foreach ($this->all() as $p) {
            foreach ([$p['owner'] ?? null, $p['advisor'] ?? null] as $pr) {
                if (is_array($pr) && isset($pr['uid']) && !isset($items[$pr['uid']])) {
                    $advs = [];
                    try {
                        $advs = $d->advisors((string) $pr['uid']);
                    } catch (\Throwable) {
                    }
                    $items[$pr['uid']] = array_merge($this->profile((string) $pr['uid']) ?? $pr, ['advisors' => $advs]);
                }
            }
        }
        $items = array_values(array_filter(
            $items,
            fn($x) => $query === '' || stripos((string) ($x['name'] ?? ''), $query) !== false || stripos((string) ($x['login'] ?? ''), $query) !== false
        ));
        $total = count($items);
        return $this->ok([
            'items' => array_slice($items, 0, $limit),
            'total' => $total,
            'nextCursor' => ($limit < $total) ? $limit : null,
        ]);
    }

    #[NoAdminRequired]
    public function assign(): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['admin'])) {
            return $this->fail('forbidden', '只有管理员可以维护关系', 403);
        }
        $student = trim((string) $this->request->getParam('studentUid', ''));
        $advisors = $this->request->getParam('advisorUids', []);
        $reason = trim((string) $this->request->getParam('reason', ''));
        if (!is_array($advisors) || $reason === '' || $student === '') {
            return $this->fail('validation_failed', '参数不完整', 400);
        }
        try {
            $this->directory()->assign((string) $this->uid(), $student, $advisors, $reason);
        } catch (\Throwable) {
            return $this->fail('assign_failed', '关系维护失败', 503);
        }
        return $this->ok(['studentUid' => $student, 'advisorUids' => $advisors]);
    }
}
