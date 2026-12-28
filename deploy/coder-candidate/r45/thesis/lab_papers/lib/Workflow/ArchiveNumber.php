<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** A number belongs to one paper across all its versions. Unused numbers may leave gaps. */
final class ArchiveNumber
{
    public static function assign(ArchiveState $archive, array &$paper, \DateTimeImmutable $when): void
    {
        if (isset($paper['number'])) {
            if (
                !is_string($paper['number']) || !preg_match('/^LAB-(\d{4})-(\d+)$/D', $paper['number'], $match)
                || ($paper['archiveYear'] ?? null) !== (int) $match[1] || (int) $match[2] < 1
            ) {
                throw new \RuntimeException('inconsistent archive number');
            }
            return;
        }

        $year = (int) $when->setTimezone(new \DateTimeZone('Asia/Singapore'))->format('Y');
        $dir = $archive->root() . '/sequences';
        if (is_link($dir) || (!is_dir($dir) && !@mkdir($dir, 0770, true) && !is_dir($dir))) {
            throw new \RuntimeException('archive sequence directory unavailable');
        }
        // Check only metadata, once on first approval, outside the global counter lock.
        // A missing or rolled-back counter must never reissue a committed number.
        $highest = 0;
        foreach ($archive->records() as $record) {
            $number = $record['number'] ?? null;
            if (is_string($number) && preg_match('/^LAB-' . $year . '-(\d+)$/D', $number, $match)) {
                $highest = max($highest, (int) $match[1]);
            }
        }
        $lock = @fopen($dir . '/.lock', 'c');
        if (!$lock || !flock($lock, LOCK_EX)) {
            throw new \RuntimeException('archive counter lock unavailable');
        }
        try {
            $path = $dir . '/' . $year . '.json';
            clearstatcache(true, $path);
            if (is_link($path)) {
                throw new \RuntimeException('unexpected archive counter');
            }
            $next = 1;
            if (file_exists($path)) {
                $raw = is_file($path) ? @file_get_contents($path, false, null, 0, 4097) : false;
                if ($raw === false || strlen($raw) > 4096) {
                    throw new \RuntimeException('unreadable archive counter');
                }
                $counter = json_decode($raw, true, flags: JSON_THROW_ON_ERROR);
                $next = $counter['next'] ?? null;
            }
            if (!is_int($next) || $next <= $highest || $next === PHP_INT_MAX) {
                throw new \RuntimeException('invalid or stale archive counter');
            }
            RecordFile::write($path, json_encode(['next' => $next + 1], JSON_THROW_ON_ERROR));
            $paper['number'] = sprintf('LAB-%d-%04d', $year, $next);
            $paper['archiveYear'] = $year;
        } finally {
            fclose($lock);
        }
    }
}
