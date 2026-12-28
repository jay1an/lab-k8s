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
    private readonly array $materials;

    public function __construct(string $root, array $paper)
    {
        $this->dir = $root . '/uploads';
        $this->paperId = $paper['id'];
        $this->owner = $paper['owner']['uid'];
        $this->version = (int) $paper['version'];
        $this->materials = array_column($paper['files'] ?? [], null, 'fileId');
    }

    /** Stable on retries, scoped to the owner's paper version. Never expose the transfer ID in a paper. */
    public function materialId(string $id): string
    {
        return substr(hash('sha256', $this->paperId . ':' . $this->version . ':' . $id), 0, 16);
    }

    public function committed(string $id): ?array
    {
        return $this->materials[$this->materialId($id)] ?? null;
    }

    public function find(string $id): ?array
    {
        return $this->committed($id) === null ? $this->record($id) : null;
    }

    private function record(string $id): ?array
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
            || ($record['version'] ?? null) !== $this->version
        ) {
            return null;
        }
        return $record;
    }

    private function journalIds(): \Generator
    {
        if (!is_dir($this->dir)) {
            return;
        }
        $files = glob($this->dir . '/*.json', GLOB_NOSORT | GLOB_ERR);
        if ($files === false) {
            throw new \RuntimeException('cannot list unfinished uploads');
        }
        foreach ($files as $file) {
            yield basename($file, '.json');
        }
    }

    /** After a crash, deleting an already committed file must not revive its transfer. */
    public function committedJournal(string $fileId): ?array
    {
        foreach ($this->journalIds() as $id) {
            if ($this->materialId($id) === $fileId && ($record = $this->record($id)) !== null) {
                return $record;
            }
        }
        return null;
    }

    public function pending(): \Generator
    {
        foreach ($this->journalIds() as $id) {
            $record = $this->find($id);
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
        try {
            RecordFile::write($file, json_encode($upload, JSON_THROW_ON_ERROR));
            return true;
        } catch (\Throwable) {
            return false;
        }
    }

    public function forget(array $upload): bool
    {
        return @unlink($this->directory($upload) . '.json');
    }
}
