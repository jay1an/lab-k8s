<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** Compare with the last return in this review round without retaining duplicate files or notes. */
final class ReviewChanges
{
    /** Fingerprint only the visible information and final material paths/content, not save events. */
    public static function capture(array $paper): array
    {
        $fields = PaperMetadata::view($paper);
        unset($fields['year']);
        $fields['advisor'] = $paper['advisor']['uid'] ?? '';
        $groups = [];
        foreach ($paper['files'] ?? [] as $file) {
            if ($file['isDir'] ?? false) {
                continue;
            }
            $path = $file['path'];
            $directory = explode('/', $path, 2)[0];
            $group = in_array($directory, PaperMetadata::FOLDERS, true) && str_contains($path, '/') ? $directory : '';
            $groups[$group][$path] = [$file['size'], !empty($file['sha256']) ? $file['sha256'] : $file['fileId']];
        }
        $digest = static fn($value) => hash('sha256', json_encode($value, JSON_THROW_ON_ERROR));
        $materials = [];
        foreach ($groups as $group => $files) {
            ksort($files, SORT_STRING);
            $materials[$group] = $digest($files);
        }
        return [
            'version' => $paper['version'],
            'revision' => $paper['revision'],
            'fields' => array_map($digest, $fields),
            'materials' => $materials,
        ];
    }

    /** Old records have no baseline. Never report them as unchanged. */
    public static function sinceReturn(array $paper): ?array
    {
        $before = $paper['reviewBaseline'] ?? null;
        if (!$before || $before['version'] !== $paper['version']) {
            return null;
        }
        // A rollback may have produced a new return without updating the baseline.
        $returned = false;
        foreach (array_reverse($paper['history']) as $event) {
            if (in_array($event['action'], ['finish', 'revise'], true)) {
                return null;
            }
            if ($event['action'] === 'return') {
                $returned = ($event['revision'] ?? null) === $before['revision'];
                break;
            }
        }
        if (!$returned) {
            return null;
        }
        $now = self::capture($paper);
        $changed = [];
        foreach (['fields', 'materials'] as $key) {
            $delta = array_diff_assoc($now[$key], $before[$key]) + array_diff_assoc($before[$key], $now[$key]);
            $changed[$key] = array_keys($delta);
        }
        return $changed;
    }
}
