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

    private function failureRoot(): string
    {
        $root = trim((string) $this->config->getAppValue('lab_papers', 'v2_failure_root', ''));
        return $root !== '' ? rtrim($root, '/') : $this->root() . '/failures';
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
            $evidence = new ArchiveEvidence($this->queueRoot());
            $receipt = $evidence->read($this->receiptRoot(), $paper, false);
            if ($receipt['status'] === 'ok') {
                $state = 'archived';
            } else {
                $failure = $evidence->read($this->failureRoot(), $paper, true);
                $state = $failure['status'] === 'ok' ? 'failed' : 'queued';
            }
        }
        return ['state' => $state, 'receipt' => $receipt, 'failure' => $failure];
    }
}
