<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/**
 * The receiver scans only <id>/vN/READY. Under the paper lock, prepare
 * .pending-vN, commit the decision to the paper, then rename the directory.
 * A process exit between those last two steps leaves a retryable locked paper.
 */
final class ArchiveHandoff
{
    public readonly string $pending;
    private readonly string $destination;

    public function __construct(ArchiveState $archive, array $paper)
    {
        $id = $paper['id'];
        $version = $paper['version'];
        if (!preg_match('/^[0-9a-f]{32}$/D', $id) || !is_int($version) || $version < 1) {
            throw new \RuntimeException('invalid archive batch');
        }
        $base = $archive->queueRoot() . '/' . $id;
        if (is_link($base)) {
            throw new \RuntimeException('unexpected queue directory');
        }
        $this->destination = $base . '/v' . $version;
        $this->pending = $base . '/.pending-v' . $version;
    }

    public function exists(): bool
    {
        return file_exists($this->destination) || is_link($this->destination);
    }

    public function awaitingPublication(): bool
    {
        return !$this->exists() && is_dir($this->pending);
    }

    private static function manifest(array $paper, array $reviewer, array $files): string
    {
        $fields = [
            'title', 'authors', 'publicationStatus', 'publishedAt', 'venue',
            'doi', 'project', 'notes', 'missingReasons',
        ];
        $batch = [
            'schema' => 2,
            'paperId' => $paper['id'],
            'version' => $paper['version'],
            'number' => $paper['number'],
            'archiveYear' => $paper['archiveYear'],
            'owner' => $paper['owner'],
            'advisor' => $paper['advisor'],
            'approvedBy' => $reviewer,
            'approvedAt' => $paper['approvedAt'],
            'metadata' => array_intersect_key($paper, array_flip($fields)),
            'files' => $files,
        ];
        $raw = json_encode($batch, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if (strlen($raw) > ArchiveEvidence::MAX_MANIFEST) {
            throw new \LengthException('manifest exceeds the receiver limit');
        }
        return $raw;
    }

    /** Copy by internal ID. Compare the staged bytes to the original upload digest. */
    public function prepare(array &$paper, array $reviewer, string $source): void
    {
        if (
            $this->exists() || is_link(dirname($this->pending)) || is_link($this->pending)
            || !@mkdir($this->pending . '/files', 0770, true)
        ) {
            throw new \RuntimeException('cannot stage approval');
        }
        $files = [];
        foreach ($paper['files'] as $entry) {
            if ($entry['isDir'] ?? false) {
                continue;
            }
            $name = $entry['path'];
            $src = $source . '/' . $entry['fileId'];
            $dst = $this->pending . '/files/' . $name;
            if (!is_file($src) || is_link($src) || filesize($src) !== $entry['size']) {
                throw new \DomainException('material unavailable');
            }
            if ((!is_dir(dirname($dst)) && !@mkdir(dirname($dst), 0770, true)) || file_exists($dst) || !@copy($src, $dst)) {
                throw new \RuntimeException('cannot copy material');
            }
            if (filesize($dst) !== $entry['size'] || hash_file('sha256', $dst) !== $entry['sha256']) {
                throw new \DomainException('changed material');
            }
            $files[] = ['path' => $name, 'size' => $entry['size'], 'sha256' => $entry['sha256']];
        }
        if (!$files) {
            throw new \DomainException('missing materials');
        }
        $raw = self::manifest($paper, $reviewer, $files);
        $paper['manifestSha256'] = hash('sha256', $raw);
        $paper['manifestFileCount'] = count($files);
        $paper['manifestTotalBytes'] = array_sum(array_column($files, 'size'));
        RecordFile::write($this->pending . '/manifest.json', $raw);
        RecordFile::write($this->pending . '/READY', $paper['manifestSha256'] . "\n");
    }

    public function publish(): bool
    {
        return !$this->exists() && !is_link($this->pending) && @rename($this->pending, $this->destination);
    }

    /** Never regenerate a signature, number or timestamp on a retry. */
    public function resume(array $paper): bool
    {
        if (!$this->awaitingPublication() || is_link($this->pending) || is_link(dirname($this->pending))) {
            return false;
        }
        $sha = $paper['manifestSha256'] ?? '';
        if (
            !preg_match('/^[0-9a-f]{64}$/D', $sha)
            || @file_get_contents($this->pending . '/READY', false, null, 0, 66) !== $sha . "\n"
            || @hash_file('sha256', $this->pending . '/manifest.json') !== $sha
        ) {
            return false;
        }
        foreach ($paper['files'] as $entry) {
            if ($entry['isDir'] ?? false) {
                continue;
            }
            $path = $this->pending . '/files/' . $entry['path'];
            if (!is_file($path) || is_link($path) || @hash_file('sha256', $path) !== $entry['sha256']) {
                return false;
            }
        }
        return $this->publish();
    }
}
