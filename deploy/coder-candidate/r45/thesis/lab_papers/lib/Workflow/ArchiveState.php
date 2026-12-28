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

    /** An empty installation has no papers directory until the first draft. */
    public function listing(): \Generator
    {
        if (!file_exists($this->papersDir()) && !is_link($this->papersDir()) && is_readable($this->root())) {
            return;
        }
        yield from $this->records();
    }

    /** Inventory for graduation and number allocation. Never treat a partial read as an empty year. */
    public function records(): \Generator
    {
        $dir = $this->papersDir();
        if (!is_dir($dir) || is_link($dir)) {
            throw new \RuntimeException('paper inventory unavailable');
        }
        foreach (new \FilesystemIterator($dir) as $file) {
            if ($file->getExtension() !== 'json') {
                continue;
            }
            $id = $file->getBasename('.json');
            if (!preg_match('/^[0-9a-f]{32}$/D', $id) || $file->isLink() || !$file->isFile()) {
                throw new \RuntimeException('invalid paper entry');
            }
            $paper = json_decode((string) file_get_contents($file->getPathname()), true, flags: JSON_THROW_ON_ERROR);
            $owner = $paper['owner']['uid'] ?? null;
            if (($paper['id'] ?? null) !== $id || !is_string($owner) || $owner === '') {
                throw new \RuntimeException('unknown paper owner');
            }
            yield $paper;
        }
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
        if ($state === 'review' && (new ArchiveHandoff($this, $paper))->exists()) {
            // A previous release could publish before saving the decision.
            // Never let a withdrawal or another signature overwrite that batch.
            $state = 'failed';
            $failure = ['status' => 'ok', 'code' => 'queue_conflict', 'at' => $paper['updatedAt'] ?? null];
        } elseif ($state === 'queued' || $state === 'archived') {
            $evidence = new ArchiveEvidence($this->queueRoot());
            $receipt = $evidence->read($this->receiptRoot(), $paper, false);
            if ($receipt['status'] === 'ok') {
                $state = 'archived';
            } else {
                if (isset($paper['approvedAt']) && (new ArchiveHandoff($this, $paper))->awaitingPublication()) {
                    $failure = ['status' => 'ok', 'code' => 'publication_pending', 'at' => $paper['approvedAt']];
                } else {
                    $failure = $evidence->read($this->failureRoot(), $paper, true);
                }
                $state = $failure['status'] === 'ok' ? 'failed' : 'queued';
            }
        }
        return ['state' => $state, 'receipt' => $receipt, 'failure' => $failure];
    }
}
