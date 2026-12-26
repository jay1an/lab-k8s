<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

use OCP\IConfig;

/** The portal and the graduation operator must agree on what counts as archived. */
final class ArchiveState
{
    public function __construct(private IConfig $config)
    {
    }

    public function v2On(): bool
    {
        return in_array(
            strtolower((string) $this->config->getAppValue('lab_papers', 'v2_enabled', 'false')),
            ['1', 'true', 'yes'],
            true
        );
    }

    public function root(): string
    {
        $r = trim((string) $this->config->getAppValue('lab_papers', 'v2_root', ''));
        if ($r === '') {
            $r = rtrim((string) $this->config->getSystemValue('datadirectory', ''), '/') . '/lab_papers/v2';
        }
        return rtrim($r, '/');
    }

    public function queueRoot(): string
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

    public function papersDir(): string
    {
        return $this->root() . '/papers';
    }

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
        if (!preg_match('/^[a-f0-9]{64}$/D', $sha)) {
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
            new \DateTimeImmutable($at);
        } catch (\Throwable) {
            return ['status' => 'invalid'];
        }
        return [
            'status' => 'ok',
            'at' => $at,
            'code' => $r['code'] ?? 'archive_failed',
        ];
    }

    public function effectiveState(array $paper): string
    {
        return $this->resolve($paper)['state'];
    }

    /** Read a receipt once so list, detail and retirement agree even during publication. */
    public function resolve(array $paper): array
    {
        $state = (string) ($paper['state'] ?? 'draft');
        $receipt = $failure = ['status' => 'none'];
        if ($state === 'queued' || $state === 'archived') {
            $receipt = $this->receipt($paper);
            if ($receipt['status'] === 'ok') {
                $state = 'archived';
            } else {
                $failure = $this->failure($paper);
                $state = $failure['status'] === 'ok' ? 'failed' : 'queued';
            }
        }
        return ['state' => $state, 'receipt' => $receipt, 'failure' => $failure];
    }

    private function receipt(array $p): array
    {
        $root = $this->receiptRoot();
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
            !is_string($expected) || !preg_match('/^[a-f0-9]{64}$/D', $expected)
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
        if ($fc < 1 || $tb < 0 || ($r['fileCount'] ?? null) !== $fc || ($r['totalBytes'] ?? null) !== $tb) {
            return ['status' => 'invalid'];
        }
        return [
            'status' => 'ok',
            'archivedAt' => $r['archivedAt'],
            'manifestSha256' => $r['manifestSha256'],
        ];
    }
}
