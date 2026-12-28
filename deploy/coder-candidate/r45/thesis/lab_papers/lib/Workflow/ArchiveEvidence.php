<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** Interpret the receiver's schema 2 evidence. Missing, invalid and verified are distinct. */
final class ArchiveEvidence
{
    public const MAX_MANIFEST = 16 * 1024 * 1024;

    public function __construct(private string $queue)
    {
    }

    private static function timestamp(mixed $value): ?\DateTimeImmutable
    {
        // PHP normalizes impossible dates and leap seconds. The receiver rejects both.
        if (
            !is_string($value)
            || !preg_match('/^(?!0000)\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-]00:00)$/D', $value)
        ) {
            return null;
        }
        try {
            $date = new \DateTimeImmutable($value);
        } catch (\Throwable) {
            return null;
        }
        if (\DateTimeImmutable::getLastErrors() || $date > new \DateTimeImmutable('+300 seconds')) {
            return null;
        }
        return $date;
    }

    /** Older approvals kept the timestamp only in the exact manifest sent to the receiver. */
    private function expected(array $paper): ?array
    {
        $sha = $paper['manifestSha256'] ?? null;
        $count = $paper['manifestFileCount'] ?? null;
        $bytes = $paper['manifestTotalBytes'] ?? null;
        $at = $paper['approvedAt'] ?? null;
        if ($at === null || $sha === null || $count === null || $bytes === null) {
            $path = $this->queue . '/' . $paper['id'] . '/v' . $paper['version'] . '/manifest.json';
            if (!is_file($path) || is_link($path)) {
                return null;
            }
            $raw = @file_get_contents($path, false, null, 0, self::MAX_MANIFEST + 1);
            if ($raw === false || strlen($raw) > self::MAX_MANIFEST) {
                return null;
            }
            $sha ??= hash('sha256', $raw);
            $manifest = json_decode($raw, true);
            if (
                !is_array($manifest) || ($manifest['schema'] ?? null) !== 2
                || ($manifest['paperId'] ?? null) !== $paper['id']
                || ($manifest['version'] ?? null) !== $paper['version']
                || ($manifest['number'] ?? null) !== $paper['number']
                || $sha !== hash('sha256', $raw)
                || !is_array($manifest['files'] ?? null) || !array_is_list($manifest['files'])
            ) {
                return null;
            }
            $total = 0;
            foreach ($manifest['files'] as $item) {
                if (!is_int($item['size'] ?? null) || $item['size'] < 0) {
                    return null;
                }
                $total += $item['size'];
            }
            $at ??= $manifest['approvedAt'] ?? null;
            $count ??= count($manifest['files']);
            $bytes ??= $total;
            if ($at !== ($manifest['approvedAt'] ?? null) || $count !== count($manifest['files']) || $bytes !== $total) {
                return null;
            }
        }
        $approved = self::timestamp($at);
        if (
            !$approved || !is_string($sha) || !preg_match('/^[a-f0-9]{64}$/D', $sha)
            || !is_int($count) || $count < 1 || !is_int($bytes) || $bytes < 0
        ) {
            return null;
        }
        return [$sha, $count, $bytes, $approved];
    }

    public function read(string $root, array $paper, bool $failure): array
    {
        $none = ['status' => 'none'];
        $bad = ['status' => 'invalid'];
        if ($root === '' || $root[0] !== '/' || is_link($root)) {
            return $none;
        }
        $id = $paper['id'] ?? null;
        $version = $paper['version'] ?? null;
        $number = $paper['number'] ?? null;
        if (
            !is_string($id) || !preg_match('/^[a-f0-9]{32}$/D', $id) || !is_int($version) || $version < 1
            || !is_string($number) || !preg_match('/^LAB-(\d{4})-\d+$/D', $number, $match)
            || ($paper['archiveYear'] ?? null) !== (int) $match[1]
        ) {
            return $bad;
        }
        $path = $root . '/' . $id . '/v' . $version . '.json';
        if (is_link(dirname($path)) || is_link($path) || !is_file($path)) {
            return $none;
        }
        $raw = @file_get_contents($path, false, null, 0, 65537);
        if ($raw === false || strlen($raw) > 65536) {
            return $bad;
        }
        $record = json_decode($raw, true);
        if (
            !is_array($record) || ($record['schema'] ?? null) !== 2
            || ($record['paperId'] ?? null) !== $id || ($record['version'] ?? null) !== $version
        ) {
            return $bad;
        }
        $expected = $this->expected($paper);
        if (!$expected || ($record['manifestSha256'] ?? null) !== $expected[0]) {
            return $bad;
        }
        [, $count, $bytes, $approved] = $expected;
        if ($failure) {
            $at = $record['at'] ?? $record['failedAt'] ?? null;
            $failed = self::timestamp($at);
            $code = $record['code'] ?? 'archive_failed';
            if (
                !$failed || $failed < $approved || !is_string($code)
                || ($record['number'] ?? $number) !== $number
                || !in_array($record['status'] ?? null, ['failed', 'error'], true)
            ) {
                return $bad;
            }
            return ['status' => 'ok', 'at' => $at, 'code' => $code];
        }
        $archived = self::timestamp($record['archivedAt'] ?? null);
        if (
            !$archived || $archived < $approved || ($record['status'] ?? null) !== 'archived'
            || ($record['number'] ?? null) !== $number || ($record['fileCount'] ?? null) !== $count
            || ($record['totalBytes'] ?? null) !== $bytes
        ) {
            return $bad;
        }
        return ['status' => 'ok', 'archivedAt' => $record['archivedAt'], 'manifestSha256' => $record['manifestSha256']];
    }
}
