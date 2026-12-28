<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** Atomic visibility for files whose callers already hold the corresponding lock. */
final class RecordFile
{
    public static function write(string $path, string $data): void
    {
        $tmp = $path . '.tmp-' . bin2hex(random_bytes(8));
        $out = @fopen($tmp, 'xb');
        if (!$out) {
            throw new \RuntimeException('cannot create record');
        }
        try {
            if (@fwrite($out, $data) !== strlen($data) || !@fflush($out) || !@fsync($out)) {
                throw new \RuntimeException('incomplete record');
            }
            if (!@fclose($out) || !@rename($tmp, $path)) {
                throw new \RuntimeException('cannot commit record');
            }
        } finally {
            if (is_resource($out)) {
                fclose($out);
            }
            if (file_exists($tmp)) {
                @unlink($tmp);
            }
        }
    }
}
