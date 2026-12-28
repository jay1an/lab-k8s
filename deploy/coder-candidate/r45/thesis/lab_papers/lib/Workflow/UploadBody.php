<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/**
 * New uploads append to the first part. The name is also a valid one-part
 * R95 upload. A pre-upgrade upload with several parts keeps its old layout.
 * Only the offset in the atomically replaced upload record is acknowledged.
 */
final class UploadBody
{
    public const MAX_CHUNK = 5 * 1024 * 1024;

    public function __construct(private string $folder, private int $offset)
    {
    }

    private function part(int $start): string
    {
        return $this->folder . '/part-' . sprintf('%08d', $start);
    }

    /** A retried request must agree with the confirmed bytes, even when a client omitted SHA-256. */
    public function matches(int $start, string $body): bool
    {
        if ($start < 0 || strlen($body) > $this->offset - $start) {
            return false;
        }
        $first = $this->part(0);
        if ($start < @filesize($first)) {
            return @file_get_contents($first, false, null, $start, strlen($body)) === $body;
        }
        $segment = $this->part($start);
        return @filesize($segment) === strlen($body) && @file_get_contents($segment) === $body;
    }

    public function append(string $body): void
    {
        $path = $this->part(0);
        if ($this->offset > 0) {
            $length = @filesize($path);
            if ($length === false) {
                throw new \RuntimeException('missing first part');
            }
            if ($length < $this->offset) {
                // Only use the old layout if the *next* fragment actually
                // exists. A truncated single part must not earn a new offset.
                if ($length === 0 || !@filesize($this->part($length))) {
                    throw new \RuntimeException('truncated upload');
                }
                RecordFile::write($this->part($this->offset), $body);
                return;
            }
        }
        $out = @fopen($path, 'c+b');
        if (!$out) {
            throw new \RuntimeException('cannot open upload');
        }
        try {
            // A crash after writing but before checkpointing can leave a tail.
            $length = fstat($out)['size'];
            if (
                $length < $this->offset || ($length > $this->offset && !ftruncate($out, $this->offset))
                || fseek($out, $this->offset) !== 0 || @fwrite($out, $body) !== strlen($body)
                || !@fflush($out) || !@fsync($out)
            ) {
                throw new \RuntimeException('cannot append complete chunk');
            }
        } finally {
            fclose($out);
        }
    }

    public function finished(): string
    {
        $first = $this->part(0);
        if ($this->offset === 0 && !file_exists($first)) {
            RecordFile::write($first, '');
        }
        $bytes = @filesize($first);
        if ($bytes === false || $bytes > $this->offset) {
            throw new \UnexpectedValueException('incorrect upload length');
        }
        if ($bytes === $this->offset) {
            return $first;
        }
        return $this->assembleOlderParts();
    }

    private function assembleOlderParts(): string
    {
        $parts = [];
        foreach (glob($this->folder . '/part-*', GLOB_NOSORT | GLOB_ERR) ?: [] as $part) {
            if (preg_match('/^part-(\d+)$/D', basename($part), $match)) {
                $parts[(int) $match[1]] = $part;
            }
        }
        ksort($parts, SORT_NUMERIC);
        $target = $this->folder . '/combined';
        $out = @fopen($target, 'wb');
        if (!$out) {
            throw new \RuntimeException('cannot assemble upload');
        }
        try {
            $total = 0;
            foreach ($parts as $start => $part) {
                if ($start !== $total || !is_file($part) || is_link($part)) {
                    throw new \UnexpectedValueException('missing fragment');
                }
                $in = @fopen($part, 'rb');
                if (!$in) {
                    throw new \RuntimeException('cannot read fragment');
                }
                try {
                    $size = fstat($in)['size'];
                    if ($size > $this->offset - $total || stream_copy_to_stream($in, $out) !== $size) {
                        throw new \UnexpectedValueException('incorrect fragment length');
                    }
                    $total += $size;
                } finally {
                    fclose($in);
                }
            }
            if ($total !== $this->offset || !fflush($out) || !fsync($out)) {
                throw new \UnexpectedValueException('incomplete upload');
            }
        } finally {
            fclose($out);
        }
        return $target;
    }
}
