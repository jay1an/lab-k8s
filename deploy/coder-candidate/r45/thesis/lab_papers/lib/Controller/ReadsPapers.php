<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;

/** Build the user-specific views and reconcile queue entries with NAS receipts. */
trait ReadsPapers
{
    private function failure(array $p): array
    {
        $root = trim((string) $this->config->getAppValue('lab_papers', 'v2_failure_root', ''));
        if ($root === '') {
            $root = $this->root() . '/failures';
        }
        if ($root === '' || $root[0] !== '/' || is_link($root)) {
            return ['status' => 'none'];
        }
        $file = $root . '/' . $p['id'] . '/v' . (int) $p['version'] . '.json';
        if (is_link($file) || !is_file($file)) {
            return ['status' => 'none'];
        }
        if (filesize($file) > 65536) {
            return ['status' => 'invalid'];
        }
        $r = json_decode((string) file_get_contents($file), true);
        $sha = (string) ($p['manifestSha256'] ?? '');
        if ($sha === '') {
            return ['status' => 'invalid'];
        }
        if (
            !is_array($r)
            || ($r['schema'] ?? null) !== 2
            || ($r['paperId'] ?? null) !== $p['id']
            || (int) ($r['version'] ?? 0) !== (int) $p['version']
            || !is_string($r['manifestSha256'] ?? null)
            || $r['manifestSha256'] !== $sha
            || !in_array(strtolower((string) ($r['status'] ?? '')), ['failed', 'error'], true)
        ) {
            return ['status' => 'invalid'];
        }
        if (isset($r['number']) && ($p['number'] ?? null) !== null && $r['number'] !== $p['number']) {
            return ['status' => 'invalid'];
        }
        $at = $r['at'] ?? $r['failedAt'] ?? null;
        if (
            !is_string($at)
            || !preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})$/', $at)
        ) {
            return ['status' => 'invalid'];
        }
        try {
            $dt = new \DateTimeImmutable($at);
        } catch (\Throwable) {
            return ['status' => 'invalid'];
        }
        return [
            'status' => 'ok',
            'reason' => (string) ($r['reason'] ?? $r['message'] ?? '归档失败'),
            'at' => $at,
            'code' => $r['code'] ?? 'archive_failed',
        ];
    }

    // A queued paper becomes archived only when its version and manifest match a receipt.
    private function effectiveState(array $p): string
    {
        $state = (string) ($p['state'] ?? 'draft');
        if ($state === 'queued') {
            if ($this->receipt($p)['status'] === 'ok') {
                return 'archived';
            }
            if ($this->failure($p)['status'] === 'ok') {
                return 'failed';
            }
        }
        return $state;
    }

    private function receipt(array $p): array
    {
        $root = $this->receiptRoot();
        if ($root === '' || $root[0] !== '/') {
            return ['status' => 'none'];
        }
        $file = $root . '/' . $p['id'] . '/v' . (int) $p['version'] . '.json';
        if (is_link($file) || !is_file($file)) {
            return ['status' => 'none'];
        }
        if (filesize($file) > 65536) {
            return ['status' => 'invalid'];
        }
        $r = json_decode((string) file_get_contents($file), true);
        if (
            !is_array($r)
            || ($r['schema'] ?? null) !== 2
            || ($r['status'] ?? null) !== 'archived'
            || ($r['paperId'] ?? null) !== $p['id']
            || (int) ($r['version'] ?? 0) !== (int) $p['version']
            || ($r['number'] ?? null) !== ($p['number'] ?? null)
            || !isset($r['manifestSha256'])
            || !is_string($r['manifestSha256'])
        ) {
            return ['status' => 'invalid'];
        }
        $expected = (string) ($p['manifestSha256'] ?? '');
        if ($expected === '') {
            $mf = $this->queueRoot() . '/' . $p['id'] . '/v' . (int) $p['version'] . '/manifest.json';
            if (is_file($mf)) {
                $expected = hash_file('sha256', $mf);
            }
        }
        if (
            $expected === ''
            || !hash_equals($expected, (string) $r['manifestSha256'])
            || !is_string($r['archivedAt'] ?? null)
            || !preg_match(
                '/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.[0-9]{1,6})?(Z|[+-]\d{2}:\d{2})$/',
                $r['archivedAt']
            )
        ) {
            return ['status' => 'invalid'];
        }
        try {
            $dt = new \DateTimeImmutable($r['archivedAt']);
        } catch (\Throwable) {
            return ['status' => 'invalid'];
        }
        if ($dt->getOffset() !== 0) {
            return ['status' => 'invalid'];
        }
        $fc = (int) ($p['manifestFileCount'] ?? -1);
        $tb = (int) ($p['manifestTotalBytes'] ?? -1);
        if ($fc < 0 || $tb < 0) {
            $mf = $this->queueRoot() . '/' . $p['id'] . '/v' . (int) $p['version'] . '/manifest.json';
            if (is_file($mf)) {
                $m = json_decode((string) file_get_contents($mf), true);
                if (is_array($m)) {
                    $fc = count($m['files'] ?? []);
                    $tb = array_sum(array_map(fn($f) => (int) ($f['size'] ?? 0), $m['files'] ?? []));
                }
            }
        }
        if (($r['fileCount'] ?? null) !== $fc || ($r['totalBytes'] ?? null) !== $tb) {
            return ['status' => 'invalid'];
        }
        return [
            'status' => 'ok',
            'archivedAt' => $r['archivedAt'],
            'manifestSha256' => $r['manifestSha256'],
        ];
    }

    private function publicationYear(array $p): ?int
    {
        if (($p['publicationStatus'] ?? '') !== 'published') {
            return null;
        }
        $d = $p['publishedAt'] ?? null;
        if (!is_string($d) || !preg_match('/^\d{4}-\d{2}-\d{2}$/', $d)) {
            return null;
        }
        $dt = \DateTimeImmutable::createFromFormat('!Y-m-d', $d);
        if ($dt === false || $dt->format('Y-m-d') !== $d) {
            return null;
        }
        return (int) $dt->format('Y');
    }

    private function dto(array $p, array $prof): array
    {
        $r = $this->receipt($p);
        $fail = $this->failure($p);
        $state = $this->effectiveState($p);
        $actions = [];
        $uid = (string) $this->uid();
        if (($p['owner']['uid'] ?? '') === $uid) {
            if (in_array($state, ['draft', 'returned'], true)) {
                $actions[] = 'save';
            }
            if (in_array($state, ['draft', 'returned'], true)) {
                $actions[] = 'submit';
            }
            if (in_array($state, ['returned', 'archived'], true)) {
                $actions[] = 'revise';
            }
            if ($state === 'review') {
                $actions[] = 'withdraw';
            }
        }
        if ($this->reviewAccess($p, $uid, $prof) && $state === 'review') {
            $actions[] = 'return';
            $actions[] = 'approve';
        }
        if ($this->reviewAccess($p, $uid, $prof) && $state === 'failed') {
            $actions[] = 'retry';
            $actions[] = 'approve';
        }
        if (!empty($prof['admin'])) {
            $actions[] = 'reassign';
        }
        if ($state === 'draft' && ($p['owner']['uid'] ?? '') === $uid) {
            $actions = ['save', 'submit'];
        }
        $out = [
            'id' => $p['id'],
            'revision' => $p['revision'],
            'version' => $p['version'],
            'number' => $p['number'] ?? null,
            'createdAt' => $p['createdAt'] ?? null,
            'updatedAt' => $p['updatedAt'] ?? null,
            'title' => $p['title'] ?? '',
            'authors' => $p['authors'] ?? [],
            'owner' => $p['owner'],
            'advisor' => $p['advisor'] ?? null,
            'year' => $this->publicationYear($p),
            'archiveYear' => $p['archiveYear'] ?? null,
            'publicationStatus' => $p['publicationStatus'] ?? 'planned',
            'publishedAt' => $p['publishedAt'] ?? null,
            'venue' => $p['venue'] ?? '',
            'doi' => $p['doi'] ?? '',
            'project' => $p['project'] ?? '',
            'notes' => $p['notes'] ?? '',
            'missingReasons' => $p['missingReasons'] ?? [],
            'notifications' => $p['notifications'] ?? [],
            'versions' => $p['versions'] ?? [],
            'state' => $state,
            'files' => $p['files'] ?? [],
            'history' => $p['history'] ?? [],
            'actions' => array_values(array_unique($actions)),
            'backupStatus' => $p['backupStatus'] ?? 'unverified',
        ];
        if ($r['status'] === 'ok') {
            $out['archivedAt'] = $r['archivedAt'] ?? null;
        }
        if ($r['status'] === 'invalid') {
            $out['receiptStatus'] = 'invalid';
        }
        if ($fail['status'] === 'ok') {
            $out['archiveFailure'] = ['reason' => $fail['reason'], 'at' => $fail['at']];
        }
        return $out;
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
        $items = [];
        foreach ($this->all() as $p) {
            if ($scope === 'all') {
                if (empty($prof['admin'])) {
                    continue;
                }
            } elseif ($scope === 'review') {
                if (
                    !$this->reviewAccess($p, (string) $this->uid(), $prof)
                    || !in_array($this->effectiveState($p), ['review', 'failed'], true)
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
        return $this->ok(['items' => $page, 'total' => $total, 'nextCursor' => $next]);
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
        if (!$this->hasAccess($p, (string) $this->uid(), $prof)) {
            return $this->fail('forbidden', '无权访问', 403);
        }
        return $this->ok($this->dto($p, $prof));
    }
}
