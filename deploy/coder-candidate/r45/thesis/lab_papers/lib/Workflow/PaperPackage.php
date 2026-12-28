<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** Verify the bytes actually packaged. libzip reads paths lazily until close(). */
final class PaperPackage
{
    public static function verify(string $path, string $json, array $materials): void
    {
        $archive = new \ZipArchive();
        if ($archive->open($path, \ZipArchive::RDONLY) !== true) {
            throw new \RuntimeException('cannot reopen paper package');
        }
        try {
            if ($archive->getFromName('paper.json') !== $json) {
                throw new \RuntimeException('paper metadata differs');
            }
            $count = 1;
            foreach ($materials as $entry) {
                if ($entry['isDir'] ?? false) {
                    continue;
                }
                $file = $archive->getStream($entry['path']);
                if (!$file) {
                    throw new \RuntimeException('missing packaged material');
                }
                try {
                    $hash = hash_init('sha256');
                    $bytes = hash_update_stream($hash, $file);
                    if ($bytes !== $entry['size'] || hash_final($hash) !== $entry['sha256']) {
                        throw new \RuntimeException('packaged material differs');
                    }
                } finally {
                    fclose($file);
                }
                $count++;
            }
            if ($archive->numFiles !== $count) {
                throw new \RuntimeException('unexpected package contents');
            }
        } finally {
            $archive->close();
        }
    }
}
