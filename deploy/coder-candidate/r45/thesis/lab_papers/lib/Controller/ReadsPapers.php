<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\PaperMetadata;
use OCA\LabPapers\Workflow\ReviewChanges;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;

/** Build the user-specific views and reconcile queue entries with NAS receipts. */
trait ReadsPapers
{
    private function dto(array $p, array $prof): array
    {
        ['state' => $state, 'receipt' => $r, 'failure' => $fail] = $this->archive->resolve($p);
        $actions = [];
        $pending = $this->revisionPending($p);
        $uid = (string) $this->uid();
        if (($p['owner']['uid'] ?? '') === $uid) {
            if (!$pending && in_array($state, ['draft', 'returned'], true)) {
                $actions[] = 'save';
                $actions[] = 'submit';
                if ($state === 'returned') {
                    $actions[] = 'finish';
                }
            }
            if (in_array($state, ['returned', 'archived'], true)) {
                $actions[] = 'revise';
            }
            if ($state === 'review') {
                $actions[] = 'withdraw';
            }
        }
        $reviewIssue = null;
        if (in_array($state, ['review', 'failed'], true) && $this->reviewAccess($p, $uid, $prof)) {
            if ($state === 'failed') {
                if (!in_array($fail['code'] ?? '', ['invalid_manifest', 'queue_conflict'], true)) {
                    $actions[] = 'retry';
                    $actions[] = 'approve';
                }
            } else {
                if ($this->canReturnToOwner($p)) {
                    $actions[] = 'return';
                }
                $reviewIssue = $this->approvalIssue($p, $prof);
                if ($reviewIssue === null) {
                    $actions[] = 'approve';
                }
            }
        }
        if (!$pending && !empty($prof['admin']) && !in_array($state, ['queued', 'failed', 'archived'], true)) {
            $actions[] = 'reassign';
        }
        $out = [
            'id' => $p['id'],
            'revision' => $p['revision'],
            'version' => $p['version'],
            'number' => $p['number'] ?? null,
            'createdAt' => $p['createdAt'] ?? null,
            'updatedAt' => $p['updatedAt'] ?? null,
            ...PaperMetadata::view($p),
            'owner' => $p['owner'],
            'advisor' => $p['advisor'] ?? null,
            'archiveYear' => $p['archiveYear'] ?? null,
            'notifications' => $p['notifications'] ?? [],
            'versions' => $p['versions'] ?? [],
            'revisionPending' => $pending,
            'state' => $state,
            'files' => $p['files'] ?? [],
            'history' => $p['history'] ?? [],
            'actions' => array_values(array_unique($actions)),
            'backupStatus' => $p['backupStatus'] ?? 'unverified',
        ];
        if ($reviewIssue !== null) {
            $out['reviewIssue'] = $reviewIssue['message'];
        }
        if ($r['status'] === 'ok') {
            $out['archivedAt'] = $r['archivedAt'] ?? null;
        }
        if ($r['status'] === 'invalid' || $fail['status'] === 'invalid') {
            $out['receiptStatus'] = 'invalid';
        }
        if ($state === 'failed' && $fail['status'] === 'ok') {
            // A filesystem error can contain internal paths. Keep raw diagnostics on the receiver.
            $reason = match ($fail['code']) {
                'publication_pending' => '审核已通过，材料交接中断。导师或管理员可重试归档。',
                'queue_conflict' => '该版本已有归档批次，请管理员核对审核记录。',
                'invalid_manifest' => '归档清单校验失败，请联系管理员核对送审记录。',
                default => '归档服务未能接收这批材料，系统会自动重试。',
            };
            $out['archiveFailure'] = ['reason' => $reason, 'at' => $fail['at']];
        }
        return $out;
    }

    /** Share the exact visibility rules with filtered spreadsheets. */
    private function scopedPapers(string $scope, array $prof): array
    {
        $items = [];
        foreach ($this->archive->listing() as $p) {
            if ($scope === 'all') {
                if (empty($prof['admin']) || !$this->active($prof)) {
                    continue;
                }
            } elseif ($scope === 'review') {
                if (
                    !$this->reviewAccess($p, (string) $this->uid(), $prof)
                    || !in_array($this->archive->effectiveState($p), ['review', 'failed'], true)
                ) {
                    continue;
                }
            } else {
                if (
                    ($p['owner']['uid'] ?? '') !== (string) $this->uid()
                    || !$this->hasAccess($p, (string) $this->uid(), $prof)
                ) {
                    continue;
                }
            }
            $items[] = $this->dto($p, $prof);
        }
        return $items;
    }

    private function filterItems(array $items, array $params): array
    {
        $get = fn($k) => trim((string) ($params[$k] ?? ''));
        $search = $get('search');
        if ($search === '') {
            $search = $get('q');
        }
        $title = $get('title');
        foreach (
            [
                'year',
                'publishedYear',
                'project',
                'student',
                'owner',
                'advisor',
                'advisorUid',
                'status',
                'workflow',
                'publicationStatus',
                'doi',
                'number',
            ] as $k
        ) {
            $v = $get($k);
            if ($v === '') {
                continue;
            }
            $items = array_values(array_filter(
                $items,
                function ($p) use ($k, $v) {
                    if ($k === 'year' || $k === 'publishedYear') {
                        return (string) ($p['year'] ?? '') === $v;
                    }
                    if ($k === 'student' || $k === 'owner') {
                        return ($p['owner']['uid'] ?? '') === $v || ($p['owner']['name'] ?? '') === $v;
                    }
                    if ($k === 'advisor' || $k === 'advisorUid') {
                        return ($p['advisor']['uid'] ?? '') === $v || ($p['advisor']['name'] ?? '') === $v;
                    }
                    if ($k === 'status' || $k === 'workflow') {
                        return ($p['state'] ?? '') === $v;
                    }
                    if ($k === 'publicationStatus') {
                        return ($p['publicationStatus'] ?? '') === $v;
                    }
                    if ($k === 'doi') {
                        return str_contains((string) ($p['doi'] ?? ''), $v);
                    }
                    if ($k === 'number') {
                        return str_contains((string) ($p['number'] ?? ''), $v);
                    }
                    if ($k === 'project') {
                        return str_contains((string) ($p['project'] ?? ''), $v);
                    }
                    return true;
                }
            ));
        }
        if ($search !== '' || $title !== '') {
            $items = array_values(array_filter(
                $items,
                function ($p) use ($search, $title) {
                    $authors = is_array($p['authors'] ?? null) ? implode(' ', (array) $p['authors']) : (string) ($p['authors'] ?? '');
                    if (
                        $search !== ''
                        && (str_contains((string) ($p['title'] ?? ''), $search) || str_contains($authors, $search) || str_contains((string) ($p['doi'] ?? ''), $search) || str_contains((string) ($p['number'] ?? ''), $search))
                    ) {
                        return true;
                    }
                    if ($title !== '' && str_contains((string) ($p['title'] ?? ''), $title)) {
                        return true;
                    }
                    return false;
                }
            ));
        }
        return array_values($items);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function me(): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $p = $this->profile((string) $this->uid());
        if (!$p) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        $advisors = [];
        try {
            $advisors = $this->directory()->advisors((string) $this->uid());
        } catch (\Throwable) {
        }
        $active = !empty($p['active']);
        $cap = [
            'create' => $active && !empty($p['student']),
            'review' => $active && (!empty($p['teacher']) || !empty($p['admin'])),
            'manage' => $active && !empty($p['admin']),
            'directory' => $active && !empty($p['admin']),
            'export' => $active && !empty($p['admin']),
            'student' => !empty($p['student']),
            'teacher' => !empty($p['teacher']),
            'admin' => !empty($p['admin']),
            'active' => $active,
        ];
        $view = ['profile' => $p, 'advisors' => $advisors, 'capabilities' => $cap];
        if ($active && $cap['teacher']) {
            try {
                $view['students'] = $this->directory()->myStudents();
            } catch (\Throwable) {
                // A temporary directory failure must not look like an empty roster.
                $view['students'] = null;
            }
        }
        return $this->ok($view);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function papers(): JSONResponse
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
        $scope = (string) $this->request->getParam('scope', 'mine');
        try {
            $items = $this->scopedPapers($scope, $prof);
        } catch (\Throwable) {
            return $this->fail('read_failed', '论文列表暂时无法完整读取，请稍后重试。', 503);
        }
        $items = $this->filterItems($items, $this->request->getParams());
        usort(
            $items,
            function ($a, $b) {
                $c = strcmp((string) ($b['updatedAt'] ?? ''), (string) ($a['updatedAt'] ?? ''));
                return ($c !== 0) ? $c : strcmp((string) $a['id'], (string) $b['id']);
            }
        );
        $total = count($items);
        $limit = (int) $this->request->getParam('limit', 100);
        if ($limit < 1 || $limit > 200) {
            $limit = 100;
        }
        $offset = (int) $this->request->getParam('offset', 0);
        $cursor = trim((string) $this->request->getParam('cursor', ''));
        if ($cursor !== '' && preg_match('/^[A-Za-z0-9_-]+$/', $cursor)) {
            $dec = base64_decode(strtr($cursor, '-_', '+/') . str_repeat('=', (4 - strlen($cursor) % 4) % 4), true);
            if ($dec !== false && ctype_digit($dec)) {
                $offset = (int) $dec;
            }
        }
        if ($offset < 0) {
            $offset = 0;
        }
        $page = array_slice($items, $offset, $limit);
        $next = null;
        if ($offset + count($page) < $total) {
            $raw = (string) ($offset + count($page));
            $next = rtrim(strtr(base64_encode($raw), '+/', '-_'), '=');
        }
        $watch = $this->request->getParam('watch');
        if ($watch === '1') {
            // Same role filter and pagination. No titles, files or feedback in background checks.
            $fields = array_flip(['id', 'revision', 'version', 'state', 'actions', 'receiptStatus', 'reviewIssue']);
            $page = array_map(static fn($item) => array_intersect_key($item, $fields), $page);
        }
        $result = ['items' => $page, 'total' => $total, 'nextCursor' => $next];
        if (in_array($watch, ['1', 'full'], true)) {
            $result['viewer'] = $this->uid();
        }
        return $this->ok($result);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function detail(string $id): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        $p = $this->load($id);
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        $uid = (string) $this->uid();
        $operation = $this->operationId();
        if ($operation !== null && $this->active($prof)) {
            // Wait out an in-flight decision before offering a manual retry.
            // Standard list and detail reads never acquire a write lock.
            $p = $this->lockedPaper($id);
            if ($p instanceof JSONResponse) {
                return $p;
            }
            $decision = $p['lastDecision'] ?? null;
            if (
                ($decision['operation'] ?? null) === $operation && $decision['actor'] === $uid
                && ($this->hasAccess($p, $uid, $prof)
                    || ($decision['action'] === 'return' && $this->reviewAccess($p, $uid, $prof)))
            ) {
                // A successful return closes the advisor's draft access.
                return $this->ok(['confirmed' => $decision['action']]);
            }
        }
        if (!$this->hasAccess($p, $uid, $prof)) {
            return $this->fail('forbidden', '无权访问', 403);
        }
        $dto = $this->dto($p, $prof);
        if ($operation !== null || $this->request->getParam('watch') === 'full') {
            $dto['viewer'] = $this->uid();
        }
        if ($dto['state'] === 'review' && $this->reviewAccess($p, (string) $this->uid(), $prof)) {
            $dto['reviewChanges'] = ReviewChanges::sinceReturn($p);
        }
        if (in_array('save', $dto['actions'], true)) {
            $dto['pendingUploads'] = $this->uploads($p)->descriptors();
        }
        return $this->ok($dto);
    }
}
