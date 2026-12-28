<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** One namespace for uploads, Files imports, folder edits, version snapshots and the NAS. */
final class MaterialPaths
{
    public const INVALID = '请改用有效文件名。manifest.json 和以“_归档”开头的名称由归档程序保留。';
    public const CONFLICT = '已有同名文件或目录，大小写不同也视为同名。请改名后再试。';

    /** @var array<string, array{string, bool, bool}> Original spelling, directory, explicitly declared. */
    private array $nodes = [];

    public static function canonical(string $name): ?string
    {
        if ($name === '' || strlen($name) > 4096 || str_contains($name, '\\') || preg_match('/[\x00-\x1F]/', $name)) {
            return null;
        }
        $path = \Normalizer::normalize($name, \Normalizer::FORM_C);
        if ($path === false || strlen($path) > 1024) {
            return null;
        }
        $parts = explode('/', $path);
        // The single-paper ZIP and the revision snapshot have their own metadata at the root.
        if (in_array(self::fold($parts[0]), ['snapshot.json', 'paper.json'], true)) {
            return null;
        }
        foreach ($parts as $part) {
            if (
                $part === '' || $part === '.' || $part === '..' || strlen($part) > 255
                || str_starts_with($part, '_归档') || self::fold($part) === 'manifest.json'
            ) {
                return null;
            }
        }
        return $path;
    }

    private static function fold(string $component): string
    {
        return mb_convert_case($component, MB_CASE_FOLD, 'UTF-8');
    }

    /** A file in Data/ and a different file in data/ still collide at their parent. */
    private function insert(string $path, bool $directory): bool
    {
        $name = $key = '';
        $components = explode('/', $path);
        $last = count($components) - 1;
        foreach ($components as $i => $part) {
            $name .= '/' . $part;
            $key .= '/' . self::fold($part);
            $isDirectory = $directory || $i !== $last;
            $explicit = $i === $last;
            if (isset($this->nodes[$key])) {
                [$old, $folder, $declared] = $this->nodes[$key];
                if ($old !== $name || !$folder || !$isDirectory || ($explicit && $declared)) {
                    return false;
                }
                $explicit = $explicit || $declared;
            }
            $this->nodes[$key] = [$name, $isDirectory, $explicit];
        }
        return true;
    }

    /** Exact and implicit directories are occupied targets too. */
    public static function inUse(iterable $files, string $path): bool
    {
        $tree = new self();
        foreach ($files as $file) {
            $tree->insert($file['path'], $file['isDir'] ?? false);
        }
        return !$tree->insert($path, false);
    }

    /** Older drafts can have names that the archive would reject. Allow renaming before submission. */
    public static function issue(array $files): ?string
    {
        $tree = new self();
        foreach ($files as $file) {
            $path = $file['path'];
            if (self::canonical($path) !== $path) {
                return $path . '。' . self::INVALID;
            }
            if (!$tree->insert($path, $file['isDir'] ?? false)) {
                return $path . '。' . self::CONFLICT;
            }
        }
        return null;
    }
}
