<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/**
 * All mutations run under the same paper lock as submission and revision.
 * Keep the existing upload IDs and layout so interrupted uploads survive upgrades.
 */
final class UploadStore
{
    private readonly string $dir;
    private readonly string $paperId;
    private readonly string $owner;
    private readonly int $version;

    public function __construct(string $root, array $paper)
    {
        $this->dir = $root . '/uploads';
        $this->paperId = $paper['id'];
        $this->owner = $paper['owner']['uid'];
        $this->version = (int) $paper['version'];
    }

    public function find(string $id): ?array
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id)) {
            return null;
        }
        $record = json_decode((string) @file_get_contents($this->dir . '/' . $id . '.json'), true);
        if (
            !is_array($record)
            || ($record['uploadId'] ?? null) !== $id
            || ($record['paperId'] ?? null) !== $this->paperId
            || ($record['owner'] ?? null) !== $this->owner
            || (int) ($record['version'] ?? 0) !== $this->version
        ) {
            return null;
        }
        return $record;
    }

    public function pending(): \Generator
    {
        if (!is_dir($this->dir)) {
            return;
        }
        $files = glob($this->dir . '/*.json', GLOB_NOSORT | GLOB_ERR);
        if ($files === false) {
            throw new \RuntimeException('cannot list unfinished uploads');
        }
        foreach ($files as $file) {
            $record = $this->find(basename($file, '.json'));
            if ($record !== null) {
                yield $record;
            }
        }
    }

    public function hasPending(): bool
    {
        return $this->pending()->valid();
    }

    /** Only exposed in an editable owner's detail response, never in a list or export. */
    public function descriptors(): array
    {
        $items = [];
        foreach ($this->pending() as $u) {
            $items[] = array_intersect_key($u, array_flip([
                'uploadId', 'path', 'size', 'sha256', 'offset',
            ]));
        }
        return $items;
    }

    public function directory(array $upload): string
    {
        return $this->dir . '/' . $upload['uploadId'];
    }

    public function create(string $path, int $size, string $sha): ?array
    {
        $upload = [
            'uploadId' => bin2hex(random_bytes(16)),
            'paperId' => $this->paperId,
            'owner' => $this->owner,
            'version' => $this->version,
            'path' => $path,
            'size' => $size,
            'sha256' => $sha,
            'offset' => 0,
        ];
        $folder = $this->directory($upload);
        if (!@mkdir($folder, 0770, true)) {
            return null;
        }
        if (!$this->checkpoint($upload)) {
            @rmdir($folder);
            return null;
        }
        return $upload;
    }

    // A second tab must see either the previous offset or the complete next one.
    public function checkpoint(array $upload): bool
    {
        $file = $this->directory($upload) . '.json';
        $tmp = $file . '.new';
        $json = json_encode($upload, JSON_THROW_ON_ERROR);
        if (@file_put_contents($tmp, $json) !== strlen($json) || !@rename($tmp, $file)) {
            @unlink($tmp);
            return false;
        }
        return true;
    }

    public function forget(array $upload): bool
    {
        return @unlink($this->directory($upload) . '.json');
    }
}
