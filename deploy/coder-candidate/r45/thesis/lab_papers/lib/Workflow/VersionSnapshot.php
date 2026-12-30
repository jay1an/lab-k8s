<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/**
 * The current paper is the commit point for a revision. A complete vN
 * directory published before that commit is recoverable, never overwritten.
 */
final class VersionSnapshot
{
    public readonly string $directory;
    public readonly string $staging;

    public function __construct(ArchiveState $archive, private readonly string $id, private readonly int $version)
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id) || $version < 1) {
            throw new \InvalidArgumentException('invalid version');
        }
        $parent = $archive->root() . '/versions/' . $id;
        if (is_link(dirname($parent)) || is_link($parent)) {
            throw new \RuntimeException('unexpected versions directory');
        }
        $this->directory = $parent . '/v' . $version;
    }

    public function exists(): bool
    {
        return file_exists($this->directory) || is_link($this->directory);
    }

    public function read(string $owner): ?array
    {
        $file = $this->directory . '/snapshot.json';
        if (is_link($this->directory) || is_link($file) || !is_file($file)) {
            return null;
        }
        $meta = json_decode((string) @file_get_contents($file), true);
        if (
            !is_array($meta) || ($meta['version'] ?? null) !== $this->version
            || ($meta['id'] ?? null) !== $this->id || ($meta['owner']['uid'] ?? null) !== $owner
        ) {
            return null;
        }
        return $meta;
    }

    /** Called under the paper lock. Return the original history entry on retry. */
    public function capture(array $paper, string $state, string $source): array
    {
        // Receipts and comparison data are private to the current review.
        // Historical snapshots may be downloaded as part of a paper package.
        unset($paper['lastDecision'], $paper['reviewBaseline']);
        $entry = [
            'version' => $this->version,
            'number' => $paper['number'] ?? null,
            'archiveYear' => $paper['archiveYear'] ?? null,
            'state' => $state,
            'revisedAt' => gmdate('c'),
            'files' => $paper['files'],
        ];
        if ($this->exists()) {
            $previous = $this->read($paper['owner']['uid']);
            $index = count($paper['versions'] ?? []);
            $time = $previous['versions'][$index]['revisedAt'] ?? null;
            if (!is_string($time) || strtotime($time) === false) {
                throw new \DomainException('invalid version history');
            }
            $entry['revisedAt'] = $time;
            $paper['versions'][] = $entry;
            if ($previous !== $paper) {
                throw new \DomainException('conflicting version history');
            }
            $this->materials($paper['files'], $this->directory, null);
            return $entry;
        }

        $paper['versions'][] = $entry;
        $stage = $this->directory . '.tmp-' . bin2hex(random_bytes(8));
        if (!@mkdir($stage, 0770, true)) {
            throw new \RuntimeException('cannot prepare version directory');
        }
        $this->staging = $stage;
        $this->materials($paper['files'], $stage, $source);
        $json = json_encode($paper, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        RecordFile::write($stage . '/snapshot.json', $json);
        if ($this->exists() || !@rename($stage, $this->directory)) {
            throw new \RuntimeException('cannot publish version');
        }
        return $entry;
    }

    /** Copy new bytes, or verify all previously published bytes before reuse. */
    private function materials(array $files, string $target, ?string $source): void
    {
        foreach ($files as $file) {
            if ($file['isDir'] ?? false) {
                continue;
            }
            $name = $file['path'];
            if (MaterialPaths::canonical($name) !== $name || !preg_match('/^[a-f0-9]{16}$/D', $file['fileId'])) {
                throw new \DomainException('invalid material path');
            }
            $copy = $target . '/' . $name;
            if ($source !== null) {
                $original = $source . '/' . $file['fileId'];
                if (!is_dir(dirname($copy)) && !@mkdir(dirname($copy), 0770, true)) {
                    throw new \RuntimeException('cannot prepare material directory');
                }
                if (!is_file($original) || is_link($original) || file_exists($copy) || !@copy($original, $copy)) {
                    throw new \RuntimeException('cannot copy material');
                }
            }
            if (
                !is_file($copy) || is_link($copy) || realpath($copy) !== $copy
                || @filesize($copy) !== $file['size'] || @hash_file('sha256', $copy) !== $file['sha256']
            ) {
                throw new \DomainException('incomplete version material');
            }
        }
    }
}
