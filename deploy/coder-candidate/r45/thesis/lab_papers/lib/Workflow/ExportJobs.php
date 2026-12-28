<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/**
 * A job has one index record, fixed after dispatch. Only the worker consumes the
 * separate .job.json request. Status reads must never rewrite either file.
 */
final class ExportJobs
{
    public const TYPES = ['bundle', 'files', 'ledger', 'audit'];
    private const RETENTION = 7 * 86400;

    private readonly string $jobs;
    private readonly string $files;

    public function __construct(string $root)
    {
        $this->jobs = $root . '/exports';
        $this->files = $root . '/export-files';
    }

    public function output(string $id, string $type): string
    {
        return $this->files . '/' . $id . ($type === 'bundle' ? '.zip' : '.xlsx');
    }

    private function prepare(string $type, int $count): array
    {
        foreach ([$this->jobs, $this->files] as $directory) {
            if (!is_dir($directory) && !@mkdir($directory, 0770, true) && !is_dir($directory)) {
                throw new \RuntimeException('export directory unavailable');
            }
        }
        $this->expire();
        $id = bin2hex(random_bytes(16));
        return [
            'id' => $id,
            'type' => $type,
            'state' => $type === 'bundle' ? 'running' : 'done',
            'createdAt' => gmdate('c'),
            'count' => $count,
            'output' => $this->output($id, $type),
        ];
    }

    public function workbook(string $type, int $count, callable $write): array
    {
        $job = $this->prepare($type, $count);
        try {
            $write($job['output']);
            $result = $this->present($job);
            if ($result['state'] !== 'done') {
                throw new \RuntimeException('empty workbook');
            }
            RecordFile::write($this->jobs . '/' . $job['id'] . '.json', json_encode($result, JSON_THROW_ON_ERROR));
            return $result;
        } catch (\Throwable $error) {
            @unlink($job['output']);
            throw $error;
        }
    }

    public function bundle(array $items, string $command, string $archiveRoot, string $workerSource): array
    {
        $job = $this->prepare('bundle', count($items));
        $base = $this->jobs . '/' . $job['id'];
        $request = $base . '.job.json';
        $job['log'] = $base . '.log';
        $payload = [
            'items' => $items,
            'archiveRoot' => $archiveRoot,
            'output' => $job['output'],
            'w1Source' => $workerSource,
            'jobId' => $job['id'],
        ];
        // Record the job before dispatch. All command arguments except the
        // fixed operator configuration are generated paths, never form values.
        RecordFile::write($request, json_encode($payload, JSON_THROW_ON_ERROR));
        try {
            RecordFile::write($base . '.json', json_encode($job, JSON_THROW_ON_ERROR));
            $out = [];
            $shell = '( ' . $command . ' ' . escapeshellarg($request)
                . '; : >' . escapeshellarg($base . '.exit')
                . ' ) </dev/null >' . escapeshellarg($job['log']) . ' 2>&1 & echo $!';
            @exec($shell, $out, $code);
            if ($code !== 0 || !ctype_digit($out[0] ?? '')) {
                throw new \RuntimeException('worker unavailable');
            }
        } catch (\Throwable $error) {
            $this->remove($job['id']);
            throw $error;
        }
        // Also keep the process ID for interrupted workers and the previous
        // release. Losing this optional update cannot cancel a dispatched job.
        $job['pid'] = $out[0];
        try {
            RecordFile::write($base . '.json', json_encode($job, JSON_THROW_ON_ERROR));
        } catch (\RuntimeException) {
            // The original index and the worker's exit marker remain usable.
        }
        return $this->present($job);
    }

    private function read(string $id): ?array
    {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id)) {
            return null;
        }
        $path = $this->jobs . '/' . $id . '.json';
        $job = json_decode((string) @file_get_contents($path), true);
        if (
            !is_array($job) || ($job['id'] ?? null) !== $id || is_link($path)
            || !in_array($job['type'] ?? null, self::TYPES, true)
            || !is_int($job['count'] ?? null) || $job['count'] < 0
            || !is_string($job['createdAt'] ?? null)
            || !preg_match('/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)$/D', $job['createdAt'])
            || strtotime($job['createdAt']) === false
        ) {
            return null;
        }
        return $job;
    }

    /** Only these display fields may leave the server. Logs and PIDs stay private. */
    private function present(array $job): array
    {
        $id = $job['id'];
        $file = $this->output($id, $job['type']);
        $running = $job['type'] === 'bundle' && ($job['state'] ?? '') === 'running';
        if ($running) {
            $pid = (string) ($job['pid'] ?? '');
            $running = !is_file($this->jobs . '/' . $id . '.exit')
                && ($pid === '' || (ctype_digit($pid) && file_exists('/proc/' . $pid)));
        }
        // The worker publishes the finished ZIP in one link. Check after
        // reading the process state so an exit cannot race a stale file stat.
        clearstatcache(true, $file);
        $done = !is_link($file) && is_file($file) && @filesize($file) > 0;
        $state = $done ? 'done' : ($running ? 'running' : 'failed');
        return [
            'id' => $id,
            'type' => $job['type'],
            'state' => $state,
            'status' => $state,
            'createdAt' => $job['createdAt'],
            'count' => $job['count'],
            'processed' => $done ? $job['count'] : 0,
            'downloadUrl' => $done ? '/index.php/apps/lab_papers/api/v2/exports/' . $id . '/download' : '',
            'message' => $state === 'failed' ? '未能生成完整文件，请重新导出。' : '',
        ];
    }

    public function status(string $id): ?array
    {
        $job = $this->read($id);
        if (!$job || strtotime($job['createdAt']) < time() - self::RETENTION) {
            return null;
        }
        return $this->present($job);
    }

    private function expire(): void
    {
        $cutoff = time() - self::RETENTION;
        foreach (glob($this->jobs . '/*.json', GLOB_NOSORT) ?: [] as $file) {
            $id = basename($file, '.json');
            if (strlen($id) !== 32 || @filemtime($file) >= $cutoff) {
                continue;
            }
            $job = $this->read($id);
            if ($job && strtotime($job['createdAt']) < $cutoff && $this->present($job)['state'] !== 'running') {
                $this->remove($id);
            }
        }
    }

    private function remove(string $id): void
    {
        foreach (['.xlsx', '.zip'] as $extension) {
            @unlink($this->files . '/' . $id . $extension);
        }
        foreach (['.job.json', '.log', '.exit', '.json'] as $extension) {
            @unlink($this->jobs . '/' . $id . $extension);
        }
    }
}
