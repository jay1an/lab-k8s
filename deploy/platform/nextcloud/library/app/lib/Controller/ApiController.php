<?php
namespace OCA\LabLibrary\Controller;

use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\IConfig;
use OCP\IGroupManager;
use OCP\IRequest;
use OCP\IUserSession;

class ApiController extends Controller {
    private IUserSession $userSession;
    private IGroupManager $groupManager;
    private IConfig $config;
    private string $staging;

    public function __construct(
        string $appName, IRequest $request, IUserSession $userSession,
        IGroupManager $groupManager, IConfig $config
    ) {
        parent::__construct($appName, $request);
        $this->userSession = $userSession;
        $this->groupManager = $groupManager;
        $this->config = $config;
        $this->staging = rtrim($this->config->getAppValue('lab_library', 'staging_root', ''), '/');
    }

    private function uid(): ?string {
        $user = $this->userSession->getUser();
        return $user === null ? null : $user->getUID();
    }

    private function canUse(string $uid): bool {
        $student = $this->config->getAppValue('lab_library', 'student_group', hash('sha256', '1_0_/lab-students'));
        $admin = $this->config->getAppValue('lab_library', 'admin_group', 'lab-library-admins');
        return $this->groupManager->isInGroup($uid, $student) || $this->groupManager->isInGroup($uid, $admin);
    }

    private function authorize(): ?JSONResponse {
        $uid = $this->uid();
        if ($uid === null) return new JSONResponse(['error' => '需要登录'], 401);
        if (!$this->canUse($uid)) return new JSONResponse(['error' => '没有公共库权限'], 403);
        if ($this->staging === '' || !is_dir($this->staging) || !is_writable($this->staging)) {
            return new JSONResponse(['error' => '上传暂存未配置'], 503);
        }
        $jobs = $this->staging . '/jobs';
        if (!is_dir($jobs) && !@mkdir($jobs, 0700, true)) {
            return new JSONResponse(['error' => '暂存目录不可用'], 503);
        }
        return null;
    }

    private function safeRelative(string $value, bool $allowEmpty = true): ?string {
        if ($value === '') return $allowEmpty ? '' : null;
        if (str_contains($value, "\0") || str_starts_with($value, '/') || str_contains($value, '\\')) return null;
        $parts = explode('/', $value);
        foreach ($parts as $part) {
            if ($part === '' || $part === '.' || $part === '..' || str_starts_with($part, '.') || strlen($part) > 255) return null;
        }
        return implode('/', $parts);
    }

    private function validName(mixed $name): bool {
        return is_string($name) && trim($name) !== '' && $this->safeRelative($name, false) !== null
            && !str_contains($name, '/') && !str_ends_with($name, '.part');
    }

    private function writeJob(string $id, array $job): void {
        $dir = $this->staging . '/jobs';
        $path = $dir . '/' . $id . '.json';
        $tmp = $path . '.tmp';
        $json = json_encode($job, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
        if (file_put_contents($tmp, $json, LOCK_EX) !== strlen($json) || !rename($tmp, $path)) {
            throw new \RuntimeException('cannot write job');
        }
        @chmod($path, 0600);
    }

    private function readJob(string $uid, string $id): ?array {
        if (!preg_match('/^[a-f0-9]{32}$/D', $id)) return null;
        $path = $this->staging . '/jobs/' . $id . '.json';
        if (is_link($path) || !is_file($path)) return null;
        $job = json_decode((string) file_get_contents($path), true);
        if (!is_array($job) || ($job['uid'] ?? null) !== $uid || ($job['job_id'] ?? null) !== $id) return null;
        return $job;
    }

    // The caller holds the old inode until it returns. A writer that lost the
    // race to replace it must recheck the new version before doing any work.
    private function lockJob(string $uid, string $id, &$lock): array|JSONResponse {
        if ($this->readJob($uid, $id) === null) return new JSONResponse(['error' => '任务不存在'], 404);
        $path = $this->staging . '/jobs/' . $id . '.json';
        $lock = @fopen($path, 'r+');
        if (!$lock || !flock($lock, LOCK_EX | LOCK_NB)) {
            return new JSONResponse(['error' => '任务处理中，请稍后重试'], 409);
        }
        clearstatcache(true, $path);
        if (fstat($lock)['ino'] !== @fileinode($path)) {
            return new JSONResponse(['error' => '任务已更新，请刷新进度'], 409);
        }
        return $this->readJob($uid, $id) ?? new JSONResponse(['error' => '任务不存在'], 404);
    }

    private function removeTree(string $path): void {
        if (!is_dir($path) && !is_file($path) && !is_link($path)) return;
        $real = realpath($path);
        $root = realpath($this->staging);
        if ($real === false || $root === false || !str_starts_with($real, $root . '/')) return;
        if (is_dir($real) && !is_link($real)) {
            foreach (scandir($real) ?: [] as $entry) {
                if ($entry !== '.' && $entry !== '..') $this->removeTree($real . '/' . $entry);
            }
            @rmdir($real);
        } else {
            @unlink($real);
        }
    }

    private function cleanupOld(string $uid): void {
        $ttl = (int) $this->config->getAppValue('lab_library', 'upload_ttl_seconds', '86400');
        foreach (glob($this->staging . '/jobs/*.json') ?: [] as $path) {
            $job = json_decode((string) file_get_contents($path), true);
            if (!is_array($job) || ($job['uid'] ?? '') !== $uid || ($job['status'] ?? '') !== 'uploading') continue;
            if (time() - (int) ($job['updated_at'] ?? $job['created_at'] ?? 0) > $ttl) {
                $id = basename($path, '.json');
                $this->removeTree($this->staging . '/chunks/' . $id);
                $this->removeTree($path);
            }
        }
    }

    #[NoAdminRequired]
    public function initUpload(): JSONResponse {
        if (($denied = $this->authorize()) !== null) return $denied;
        $uid = (string) $this->uid();
        $this->cleanupOld($uid);
        $library = (string) $this->request->getParam('library', '');
        if (!in_array($library, ['datasets', 'models'], true)) return new JSONResponse(['error' => '无效的公共库'], 400);
        $path = $this->safeRelative((string) $this->request->getParam('path', ''));
        $name = $this->request->getParam('name', '');
        if ($path === null || !$this->validName($name)) return new JSONResponse(['error' => '无效的文件路径'], 400);
        $size = $this->request->getParam('size');
        $max = (int) $this->config->getAppValue('lab_library', 'max_file_size', (string) (10 * 1024 * 1024 * 1024));
        if (!is_numeric($size) || (int) $size < 1 || (int) $size > $max) return new JSONResponse(['error' => '文件大小无效'], 400);
        $sha = $this->request->getParam('sha256', '');
        if ($sha !== '' && (!is_string($sha) || !preg_match('/^[a-f0-9]{64}$/i', $sha))) return new JSONResponse(['error' => '摘要无效'], 400);
        $id = bin2hex(random_bytes(16));
        $chunk = (int) $this->config->getAppValue('lab_library', 'chunk_size', (string) (5 * 1024 * 1024));
        $chunk = max(1, min($chunk, 32 * 1024 * 1024));
        $job = [
            'job_id' => $id, 'uid' => $uid, 'library' => $library, 'path' => $path, 'name' => $name,
            'size' => (int) $size, 'sha256' => strtolower($sha), 'status' => 'uploading',
            'chunk_size' => $chunk, 'received' => [], 'created_at' => time(), 'updated_at' => time(),
        ];
        $this->writeJob($id, $job);
        return new JSONResponse(['job_id' => $id, 'chunk_size' => $chunk]);
    }

    #[NoAdminRequired]
    public function uploadChunk(): JSONResponse {
        if (($denied = $this->authorize()) !== null) return $denied;
        $uid = (string) $this->uid();
        $id = (string) $this->request->getParam('job_id', '');
        $index = $this->request->getParam('index');
        $job = $this->lockJob($uid, $id, $lock);
        if ($job instanceof JSONResponse) return $job;
        if (($job['status'] ?? '') !== 'uploading') return new JSONResponse(['error' => '任务状态无效'], 409);
        if (!is_numeric($index) || (int) $index < 0) return new JSONResponse(['error' => '分片序号无效'], 400);
        $index = (int) $index;
        $chunkSize = (int) $job['chunk_size'];
        $expectedChunks = (int) ceil($job['size'] / $chunkSize);
        if ($index >= $expectedChunks) return new JSONResponse(['error' => '分片序号超出范围'], 400);
        $body = file_get_contents('php://input');
        if (!is_string($body)) $body = '';
        $limit = $index === $expectedChunks - 1 ? $job['size'] - $index * $chunkSize : $chunkSize;
        if (strlen($body) !== $limit) return new JSONResponse(['error' => '分片长度不符'], 400);
        $dir = $this->staging . '/chunks/' . $id;
        if (!is_dir($dir) && !@mkdir($dir, 0700, true)) return new JSONResponse(['error' => '暂存目录不可用'], 503);
        $part = $dir . '/' . $index . '.part';
        if (file_put_contents($part, $body, LOCK_EX) !== $limit) return new JSONResponse(['error' => '暂存写入失败'], 503);
        @chmod($part, 0600);
        $received = $job['received'] ?? [];
        if (!in_array($index, $received, true)) $received[] = $index;
        $job['received'] = $received;
        $job['updated_at'] = time();
        $this->writeJob($id, $job);
        return new JSONResponse(['received' => count($received), 'chunks' => $expectedChunks]);
    }

    #[NoAdminRequired]
    public function completeUpload(): JSONResponse {
        if (($denied = $this->authorize()) !== null) return $denied;
        $uid = (string) $this->uid();
        $id = (string) $this->request->getParam('job_id', '');
        $job = $this->lockJob($uid, $id, $lock);
        if ($job instanceof JSONResponse) return $job;
        if (($job['status'] ?? '') !== 'uploading') return new JSONResponse(['error' => '任务状态无效'], 409);
        $chunkSize = (int) $job['chunk_size'];
        $expectedChunks = (int) ceil($job['size'] / $chunkSize);
        if (count($job['received'] ?? []) !== $expectedChunks) return new JSONResponse(['error' => '还有未完成的分片'], 409);
        $dir = $this->staging . '/chunks/' . $id;
        $files = $this->staging . '/files';
        if (!is_dir($files) && !@mkdir($files, 0700, true)) return new JSONResponse(['error' => '暂存目录不可用'], 503);
        $source = $files . '/' . $id;
        $out = fopen($source, 'wb');
        $hash = hash_init('sha256');
        if ($out === false) return new JSONResponse(['error' => '暂存写入失败'], 503);
        try {
            for ($i = 0; $i < $expectedChunks; $i++) {
                $part = $dir . '/' . $i . '.part';
                if (!is_file($part)) throw new \RuntimeException('missing chunk');
                $in = fopen($part, 'rb');
                if ($in === false) throw new \RuntimeException('read chunk');
                $written = 0;
                while (!feof($in)) {
                    $buf = fread($in, 1024 * 1024);
                    if ($buf === false) throw new \RuntimeException('read chunk');
                    if ($buf === false || ($buf === '' && !feof($in))) throw new \RuntimeException('read failed');
                    $written += strlen($buf);
                    hash_update($hash, $buf);
                    if (fwrite($out, $buf) !== strlen($buf)) throw new \RuntimeException('write failed');
                }
                fclose($in);
                $limit = $i === $expectedChunks - 1 ? $job['size'] - $i * $chunkSize : $chunkSize;
                if ($written !== $limit) throw new \RuntimeException('wrong chunk length');
            }
            if (!fflush($out)) throw new \RuntimeException('flush failed');
            $digest = hash_final($hash);
            $actual = filesize($source);
            $declared = (int) $job['size'];
            if ($actual !== $declared) throw new \RuntimeException('size mismatch');
            if (!empty($job['sha256']) && !hash_equals($job['sha256'], $digest)) throw new \RuntimeException('hash mismatch');
            @chmod($source, 0600);
            $job['status'] = 'ready';
            $job['sha256'] = $digest;
            $job['completed_at'] = time();
            $job['updated_at'] = time();
            $this->writeJob($id, $job);
            $this->removeTree($dir);
            return new JSONResponse(['job_id' => $id, 'status' => 'ready']);
        } catch (\Throwable $e) {
            @fclose($out);
            @unlink($source);
            $this->removeTree($dir);
            return new JSONResponse(['error' => '文件校验失败'], 422);
        } finally {
            if (is_resource($out)) @fclose($out);
        }
    }

    private function summary(array $job): array {
        return [
            'job_id' => $job['job_id'],
            'library' => $job['library'],
            'path' => $job['path'],
            'name' => $job['name'],
            'size' => $job['size'],
            'status' => $job['status'] ?? 'unknown',
            'message' => $job['message'] ?? '',
            'received' => count($job['received'] ?? []),
        ];
    }

    #[NoAdminRequired]
    public function status(): JSONResponse {
        $uid = $this->uid();
        if ($uid === null) return new JSONResponse(['error' => '需要登录'], 401);
        if (!$this->canUse($uid)) return new JSONResponse(['error' => '没有公共库权限'], 403);
        $batch = $this->request->getParam('ids');
        if ($batch !== null) {
            if (!is_string($batch) || !preg_match('/^[a-f0-9]{32}(,[a-f0-9]{32}){0,39}$/D', $batch)) {
                return new JSONResponse(['error' => '任务列表无效'], 400);
            }
            $items = [];
            foreach (array_unique(explode(',', $batch)) as $id) {
                $job = $this->readJob($uid, $id);
                if ($job !== null) $items[] = $this->summary($job);
            }
            return new JSONResponse(['items' => $items]);
        }
        $job = $this->readJob($uid, (string) $this->request->getParam('job_id', ''));
        if ($job === null) return new JSONResponse(['error' => '任务不存在'], 404);
        return new JSONResponse($this->summary($job));
    }

    #[NoAdminRequired]
    public function retry(): JSONResponse {
        if (($denied = $this->authorize()) !== null) return $denied;
        $uid = (string) $this->uid();
        $id = (string) $this->request->getParam('job_id', '');
        $job = $this->lockJob($uid, $id, $lock);
        if ($job instanceof JSONResponse) return $job;
        if (!in_array($job['status'] ?? '', ['failed', 'conflict'], true)) return new JSONResponse(['error' => '当前状态不可重试'], 409);
        $name = $this->request->getParam('name');
        if ($name !== null) {
            if ($job['status'] !== 'conflict') return new JSONResponse(['error' => '只有同名冲突的暂存文件可以换名'], 409);
            if (!$this->validName($name) || $name === $job['name']) return new JSONResponse(['error' => '请填写有效的新文件名'], 400);
            if ($this->request->getParam('previous_name') !== $job['name']) return new JSONResponse(['error' => '文件名已更新，请刷新进度'], 409);
            $job['name'] = $name;
        }
        if (!is_file($this->staging . '/files/' . $id)) return new JSONResponse(['error' => '暂存源已清理'], 410);
        $job['status'] = 'ready';
        $job['message'] = '';
        $job['updated_at'] = time();
        $this->writeJob($id, $job);
        return new JSONResponse($this->summary($job));
    }
}
