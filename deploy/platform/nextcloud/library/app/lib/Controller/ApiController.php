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

    private function writeJob(string $id, array $job): void {
        $dir = $this->staging . '/jobs';
        $path = $dir . '/' . $id . '.json';
        $tmp = $path . '.tmp';
        $json = json_encode($job, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
        if (file_put_contents($tmp, $json, LOCK_EX) === false || !rename($tmp, $path)) {
            throw new \RuntimeException('cannot write job');
        }
        @chmod($path, 0600);
    }

    private function readJob(string $uid, string $id): ?array {
        if ($id === '' || !preg_match('/^[a-f0-9]{32}$/', $id)) return null;
        $path = $this->staging . '/jobs/' . $id . '.json';
        if (is_link($path) || !is_file($path)) return null;
        $job = json_decode((string) file_get_contents($path), true);
        if (!is_array($job) || ($job['uid'] ?? null) !== $uid) return null;
        return $job;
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
        $name = $this->safeRelative((string) $this->request->getParam('name', ''), false);
        if ($path === null || $name === null || str_contains($name, '/') || str_starts_with($name, '.') || str_ends_with($name, '.part')) return new JSONResponse(['error' => '无效的文件路径'], 400);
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
        $job = $this->readJob($uid, $id);
        if ($job === null) return new JSONResponse(['error' => '任务不存在'], 404);
        if (($job['status'] ?? '') !== 'uploading') return new JSONResponse(['error' => '任务状态无效'], 409);
        if (!is_numeric($index) || (int) $index < 0) return new JSONResponse(['error' => '分片序号无效'], 400);
        $index = (int) $index;
        $chunkSize = (int) $job['chunk_size'];
        $expectedChunks = (int) ceil($job['size'] / $chunkSize);
        if ($index >= $expectedChunks) return new JSONResponse(['error' => '分片序号超出范围'], 400);
        $body = file_get_contents('php://input');
        if (!is_string($body)) $body = '';
        $limit = $index === $expectedChunks - 1 ? $job['size'] - $index * $chunkSize : $chunkSize;
        if (strlen($body) > $limit) return new JSONResponse(['error' => '分片过大'], 400);
        $dir = $this->staging . '/chunks/' . $id;
        if (!is_dir($dir) && !@mkdir($dir, 0700, true)) return new JSONResponse(['error' => '暂存目录不可用'], 503);
        $part = $dir . '/' . $index . '.part';
        if (file_put_contents($part, $body, LOCK_EX) === false) return new JSONResponse(['error' => '暂存写入失败'], 503);
        @chmod($part, 0600);
        $received = array_values(array_unique(array_merge($job['received'] ?? [], [$index])));
        sort($received);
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
        $job = $this->readJob($uid, $id);
        if ($job === null) return new JSONResponse(['error' => '任务不存在'], 404);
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
                    $written += strlen($buf);
                    hash_update($hash, $buf);
                    fwrite($out, $buf);
                }
                fclose($in);
                $limit = $i === $expectedChunks - 1 ? $job['size'] - $i * $chunkSize : $chunkSize;
                if ($written > $limit) throw new \RuntimeException('chunk too large');
            }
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

    #[NoAdminRequired]
    public function status(): JSONResponse {
        $uid = $this->uid();
        if ($uid === null) return new JSONResponse(['error' => '需要登录'], 401);
        if (!$this->canUse($uid)) return new JSONResponse(['error' => '没有公共库权限'], 403);
        $id = (string) $this->request->getParam('job_id', '');
        $job = $this->readJob($uid, $id);
        if ($job === null) return new JSONResponse(['error' => '任务不存在'], 404);
        return new JSONResponse([
            'job_id' => $id,
            'status' => $job['status'] ?? 'unknown',
            'message' => $job['message'] ?? '',
            'received' => count($job['received'] ?? []),
        ]);
    }

    #[NoAdminRequired]
    public function retry(): JSONResponse {
        if (($denied = $this->authorize()) !== null) return $denied;
        $uid = (string) $this->uid();
        $id = (string) $this->request->getParam('job_id', '');
        $job = $this->readJob($uid, $id);
        if ($job === null) return new JSONResponse(['error' => '任务不存在'], 404);
        if (!in_array($job['status'] ?? '', ['failed', 'conflict'], true)) return new JSONResponse(['error' => '当前状态不可重试'], 409);
        if (!is_file($this->staging . '/files/' . $id)) return new JSONResponse(['error' => '暂存源已清理'], 410);
        $job['status'] = 'ready';
        $job['message'] = '';
        $job['updated_at'] = time();
        $this->writeJob($id, $job);
        return new JSONResponse(['job_id' => $id, 'status' => 'ready']);
    }
}
