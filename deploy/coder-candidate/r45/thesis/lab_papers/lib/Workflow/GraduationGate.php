<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/**
 * A short reservation spans the handoff between the two Policy leases.
 * Only submit can introduce an outstanding review. It takes the same lock.
 * A crashed preflight cannot permanently prevent a student from submitting.
 */
final class GraduationGate
{
    private const RESERVATION_SECONDS = 15 * 60;

    /** @var resource The handle is released when this operation ends. */
    private $lock;
    private string $marker;

    public function __construct(private ArchiveState $archive, private string $uid)
    {
        $root = $archive->root();
        if (!$archive->v2On() || $uid === '' || !str_starts_with($root, '/') || !is_dir($root) || is_link($root)) {
            throw new \RuntimeException('paper service unavailable');
        }
        $dir = $root . '/locks';
        if (is_link($dir) || (!is_dir($dir) && !@mkdir($dir, 0770, true) && !is_dir($dir))) {
            throw new \RuntimeException('paper locks unavailable');
        }
        $base = $dir . '/student-' . hash('sha256', $uid);
        $this->marker = $base . '.closing';
        $this->lock = fopen($base . '.lock', 'c');
        if (!$this->lock || !flock($this->lock, LOCK_EX)) {
            throw new \RuntimeException('student lock unavailable');
        }
    }

    public function reserved(): bool
    {
        if (!file_exists($this->marker)) {
            return false;
        }
        $expires = file_get_contents($this->marker);
        if (!is_string($expires) || !ctype_digit($expires)) {
            throw new \RuntimeException('graduation reservation unreadable');
        }
        if ((int) $expires > time()) {
            return true;
        }
        unlink($this->marker);
        return false;
    }

    /** Return only a reason code to the account operator, never the document or its title. */
    public function reserve(): string
    {
        $dir = $this->archive->papersDir();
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
            if ($owner !== $this->uid) {
                continue;
            }
            if (!isset($paper['state']) || !is_int($paper['version'] ?? null) || $paper['version'] < 1) {
                throw new \RuntimeException('invalid paper state');
            }
            $state = $this->archive->effectiveState($paper);
            if (in_array($state, ['review', 'returned', 'queued', 'failed'], true)) {
                return 'papers_' . $state;
            }
            if (!in_array($state, ['draft', 'archived'], true)) {
                throw new \RuntimeException('unknown paper state');
            }
        }
        $value = (string) (time() + self::RESERVATION_SECONDS);
        $tmp = $this->marker . '.tmp';
        if (file_put_contents($tmp, $value) !== strlen($value) || !rename($tmp, $this->marker)) {
            throw new \RuntimeException('cannot reserve graduation');
        }
        return 'clear';
    }
}
