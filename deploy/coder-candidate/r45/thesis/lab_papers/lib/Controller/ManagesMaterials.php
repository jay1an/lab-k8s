<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\Response;
use OCP\AppFramework\Http\StreamResponse;

/** Draft file operations, chunked uploads and permission-checked downloads. */
trait ManagesMaterials
{
    private function cleanPath(string $path): ?string
    {
        $path = trim($path, '/');
        if (
            $path === ''
            || str_contains($path, '..')
            || str_starts_with($path, '/')
            || $path === 'MANIFEST.json'
        ) {
            return null;
        }
        return $path;
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function files(string $id): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        $p = $this->load($id);
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (!$this->hasAccess($p, (string) $this->uid(), $prof)) {
            return $this->fail('forbidden', '无权访问', 403);
        }
        return $this->ok(['items' => $p['files'] ?? [], 'total' => count($p['files'] ?? [])]);
    }

    private function editablePaper(string $id): array|JSONResponse
    {
        $prof = $this->profile((string) $this->uid());
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        $this->lockPaper($id);
        $p = $this->load($id);
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (
            ($p['owner']['uid'] ?? '') !== (string) $this->uid()
            || empty($prof['active'])
            || empty($prof['student'])
            || !in_array($p['state'] ?? '', ['draft', 'returned'], true)
        ) {
            return $this->fail('forbidden', '当前状态不可编辑文件', 403);
        }
        return [$p, $prof];
    }

    #[NoAdminRequired]
    public function mkdirFile(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $path = $this->cleanPath((string) $this->request->getParam('path', ''));
        if (!$path) {
            return $this->fail('validation_failed', '目录路径无效', 400);
        }
        foreach ($p['files'] ?? [] as $f) {
            if (($f['path'] ?? '') === $path) {
                return $this->fail('exists', '目录已存在', 409);
            }
        }
        $p['files'][] = [
            'fileId' => bin2hex(random_bytes(8)),
            'path' => $path,
            'size' => 0,
            'sha256' => '',
            'isDir' => true,
        ];
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'mkdir');
        $this->savePaper($p);
        return $this->ok(['path' => $path, 'isDir' => true]);
    }

    #[NoAdminRequired]
    public function renameFile(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $fid = (string) $this->request->getParam('fileId', '');
        $path = $this->cleanPath((string) $this->request->getParam('path', ''));
        if (!$path) {
            return $this->fail('validation_failed', '新路径无效', 400);
        }
        $ok = false;
        foreach ($p['files'] as &$f) {
            if (($f['fileId'] ?? '') === $fid) {
                foreach ($p['files'] as $g) {
                    if (($g['path'] ?? '') === $path && ($g['fileId'] ?? '') !== $fid) {
                        unset($f);
                        return $this->fail('exists', '目标路径已存在', 409);
                    }
                }
                $f['path'] = $path;
                $ok = true;
                break;
            }
        }
        unset($f);
        if (!$ok) {
            return $this->fail('not_found', '文件不存在', 404);
        }
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'rename');
        $this->savePaper($p);
        return $this->ok(['fileId' => $fid, 'path' => $path]);
    }

    #[NoAdminRequired]
    public function deleteFile(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $fid = (string) $this->request->getParam('fileId', '');
        $found = false;
        $next = [];
        foreach ($p['files'] ?? [] as $f) {
            if (($f['fileId'] ?? '') === $fid) {
                $found = true;
                if (!($f['isDir'] ?? false)) {
                    @unlink($this->filesDir($id) . '/' . $f['fileId']);
                }
            } else {
                $next[] = $f;
            }
        }
        if (!$found) {
            return $this->fail('not_found', '文件不存在', 404);
        }
        $p['files'] = $next;
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'delete');
        $this->savePaper($p);
        return $this->ok(['deleted' => $fid]);
    }

    #[NoAdminRequired]
    public function importFile(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $nodeId = (int) $this->request->getParam('nodeId', 0);
        if ($nodeId <= 0) {
            return $this->fail('node_required', '请选择有权读取的 Nextcloud 文件', 400);
        }
        try {
            $folder = $this->rootFolder->getUserFolder((string) $this->uid());
            $nodes = $folder->getById($nodeId);
            if (!$nodes) {
                return $this->fail('forbidden', '文件不可读', 403);
            }
            $node = $nodes[0];
            if (!$node->isReadable()) {
                return $this->fail('forbidden', '文件不可读', 403);
            }
            $name = basename($node->getName());
            $path = $this->cleanPath((string) $this->request->getParam('path', $name));
            if (!$path) {
                return $this->fail('validation_failed', '目标路径无效', 400);
            }
            $tmp = $this->root() . '/uploads/.import-' . bin2hex(random_bytes(6));
            @mkdir($this->root() . '/uploads', 0770, true);
            $in = $node->fopen('rb');
            $out = fopen($tmp, 'wb');
            if (!$in || !$out) {
                if (is_resource($in)) {
                    fclose($in);
                }
                if (is_resource($out)) {
                    fclose($out);
                }
                @unlink($tmp);
                return $this->fail('write_failed', '文件导入失败', 503);
            }
            stream_copy_to_stream($in, $out);
            fclose($in);
            fclose($out);
        } catch (\Throwable) {
            return $this->fail('forbidden', '文件不可读', 403);
        }
        return $this->storePath($p, $path, $tmp, 'import');
    }

    #[NoAdminRequired]
    public function initUpload(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $path = $this->cleanPath((string) $this->request->getParam('path', ''));
        if (!$path || strlen($path) > 1024) {
            return $this->fail('validation_failed', '上传路径无效', 400);
        }
        $size = (int) $this->request->getParam('size', 0);
        if ($size < 0) {
            return $this->fail('validation_failed', '大小无效', 400);
        }
        $sha = (string) $this->request->getParam('sha256', '');
        $uploads = $this->root() . '/uploads';
        @mkdir($uploads, 0770, true);
        $uploadId = null;
        $offset = 0;
        foreach (glob($uploads . '/*.json') ?: [] as $f) {
            $u = json_decode((string) file_get_contents($f), true);
            if (
                is_array($u)
                && ($u['paperId'] ?? '') === $id
                && ($u['owner'] ?? '') === (string) $this->uid()
                && (int) ($u['version'] ?? 0) === (int) $p['version']
                && ($u['path'] ?? '') === $path
                && ($u['size'] ?? -1) === $size
                && ($u['sha256'] ?? '') === $sha
            ) {
                $uploadId = $u['uploadId'];
                $offset = (int) ($u['offset'] ?? 0);
                break;
            }
        }
        if ($uploadId === null) {
            $uploadId = bin2hex(random_bytes(16));
            $u = [
                'uploadId' => $uploadId,
                'paperId' => $id,
                'owner' => (string) $this->uid(),
                'version' => (int) $p['version'],
                'path' => $path,
                'size' => $size,
                'sha256' => $sha,
                'offset' => 0,
            ];
            file_put_contents($uploads . '/' . $uploadId . '.json', json_encode($u));
            @mkdir($uploads . '/' . $uploadId, 0770, true);
            $offset = 0;
        }
        return $this->ok(['uploadId' => $uploadId, 'chunkSize' => 1048576, 'offset' => $offset]);
    }

    #[NoAdminRequired]
    public function chunk(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $uploadId = (string) $this->request->getParam('uploadId', '');
        $offset = (int) $this->request->getParam('offset', -1);
        if (!preg_match('/^[a-f0-9]{32}$/', $uploadId) || $offset < 0) {
            return $this->fail('validation_failed', '分片参数无效', 400);
        }
        $f = $this->root() . '/uploads/' . $uploadId . '.json';
        $u = json_decode((string) @file_get_contents($f), true);
        if (
            !is_array($u)
            || ($u['paperId'] ?? '') !== $id
            || ($u['owner'] ?? '') !== (string) $this->uid()
            || (int) ($u['version'] ?? 0) !== (int) $p['version']
        ) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        $cur = (int) $u['offset'];
        $part = $this->root() . '/uploads/' . $uploadId . '/part-' . sprintf('%08d', $offset);
        if ($offset < $cur) {
            if (!is_file($part) || $offset + filesize($part) > $cur) {
                return $this->fail('conflict', '分片偏移不一致', 409);
            }
            return $this->ok(['offset' => $cur]);
        }
        if ($offset !== $cur) {
            return $this->fail('conflict', '分片偏移不一致', 409);
        }
        $in = @fopen('php://input', 'rb');
        $out = @fopen($part, 'wb');
        if (!$in || !$out) {
            if (is_resource($in)) {
                fclose($in);
            }
            if (is_resource($out)) {
                fclose($out);
            }
            return $this->fail('upload_failed', '分片写入失败', 503);
        }
        $written = stream_copy_to_stream($in, $out);
        fclose($in);
        fclose($out);
        if ($written === false) {
            return $this->fail('upload_failed', '分片写入失败', 503);
        }
        if ($cur + (int) $written > (int) $u['size']) {
            @unlink($part);
            return $this->fail('too_long', '分片超出声明大小', 409);
        }
        $u['offset'] = $cur + (int) $written;
        file_put_contents($f, json_encode($u));
        return $this->ok(['offset' => $u['offset']]);
    }

    #[NoAdminRequired]
    public function complete(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $uploadId = (string) $this->request->getParam('uploadId', '');
        $f = $this->root() . '/uploads/' . $uploadId . '.json';
        $u = json_decode((string) @file_get_contents($f), true);
        if (
            !is_array($u)
            || ($u['paperId'] ?? '') !== $id
            || ($u['owner'] ?? '') !== (string) $this->uid()
            || (int) ($u['version'] ?? 0) !== (int) $p['version']
        ) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        if ((int) $u['offset'] !== (int) $u['size']) {
            return $this->fail('incomplete', '上传尚未完成', 409);
        }
        $parts = [];
        foreach (glob($this->root() . '/uploads/' . $uploadId . '/part-*') ?: [] as $part) {
            if (preg_match('/^part-(\d+)$/', basename($part), $m)) {
                $parts[(int) $m[1]] = $part;
            }
        }
        ksort($parts);
        $combined = $this->root() . '/uploads/' . $uploadId . '/combined';
        $out = fopen($combined, 'wb');
        if (!$out) {
            return $this->fail('write_failed', '文件写入失败', 503);
        }
        $pos = 0;
        foreach ($parts as $off => $part) {
            if ((int) $off !== $pos) {
                fclose($out);
                return $this->fail('chunk_gap', '分片不连续或不完整', 409);
            }
            $sz = filesize($part);
            if ($pos + (int) $sz > (int) $u['size']) {
                fclose($out);
                return $this->fail('too_long', '分片超出声明大小', 409);
            }
            $in = fopen($part, 'rb');
            if (!$in) {
                fclose($out);
                return $this->fail('write_failed', '文件写入失败', 503);
            }
            stream_copy_to_stream($in, $out);
            fclose($in);
            $pos += (int) $sz;
        }
        fclose($out);
        if (
            $pos !== (int) $u['size']
            || filesize($combined) !== (int) $u['size']
            || $u['sha256'] !== '' && hash_file('sha256', $combined) !== $u['sha256']
        ) {
            return $this->fail('checksum_mismatch', '上传摘要不一致', 409);
        }
        $res = $this->storePath($p, (string) $u['path'], $combined, 'complete');
        if ($res instanceof JSONResponse && $res->getStatus() === 200) {
            @unlink($f);
            $this->removeTree($this->root() . '/uploads/' . $uploadId);
        }
        return $res;
    }

    private function storeFile(array $p, array $prof, string $path, string $content, string $action): JSONResponse
    {
        foreach ($p['files'] ?? [] as $f) {
            if (($f['path'] ?? '') === $path) {
                return $this->fail('exists', '文件已存在', 409);
            }
        }
        $fid = bin2hex(random_bytes(8));
        @mkdir($this->filesDir($p['id']), 0770, true);
        $dst = $this->filesDir($p['id']) . '/' . $fid;
        if (file_put_contents($dst, $content, LOCK_EX) === false) {
            return $this->fail('write_failed', '文件写入失败', 503);
        }
        $entry = [
            'fileId' => $fid,
            'path' => $path,
            'size' => strlen($content),
            'sha256' => hash('sha256', $content),
            'isDir' => false,
        ];
        $p['files'][] = $entry;
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, $action);
        $this->savePaper($p);
        return $this->ok($entry, 200);
    }

    #[NoAdminRequired]
    public function cancelUpload(string $id): JSONResponse
    {
        $x = $this->editablePaper($id);
        if ($x instanceof JSONResponse) {
            return $x;
        }
        [$p, $prof] = $x;
        $uploadId = (string) $this->request->getParam('uploadId', '');
        if (!preg_match('/^[a-f0-9]{32}$/', $uploadId)) {
            return $this->fail('validation_failed', '上传标识无效', 400);
        }
        $f = $this->root() . '/uploads/' . $uploadId . '.json';
        $u = json_decode((string) @file_get_contents($f), true);
        if (
            !is_array($u)
            || ($u['paperId'] ?? '') !== $id
            || ($u['owner'] ?? '') !== (string) $this->uid()
            || (int) ($u['version'] ?? 0) !== (int) $p['version']
        ) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        @unlink($f);
        $this->removeTree($this->root() . '/uploads/' . $uploadId);
        return $this->ok(['cancelled' => $uploadId]);
    }

    private function storePath(array $p, string $path, string $tmp, string $action): JSONResponse
    {
        foreach ($p['files'] ?? [] as $f) {
            if (($f['path'] ?? '') === $path) {
                @unlink($tmp);
                return $this->fail('exists', '文件已存在', 409);
            }
        }
        $fid = bin2hex(random_bytes(8));
        @mkdir($this->filesDir($p['id']), 0770, true);
        $dst = $this->filesDir($p['id']) . '/' . $fid;
        if (!@rename($tmp, $dst)) {
            if (!copy($tmp, $dst)) {
                @unlink($tmp);
                return $this->fail('write_failed', '文件写入失败', 503);
            }
            @unlink($tmp);
        }
        $size = filesize($dst);
        $sha = hash_file('sha256', $dst);
        $entry = [
            'fileId' => $fid,
            'path' => $path,
            'size' => $size,
            'sha256' => $sha,
            'isDir' => false,
        ];
        $p['files'][] = $entry;
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, $action);
        $this->savePaper($p);
        return $this->ok($entry, 200);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function download(string $id): Response
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        $p = $this->load($id);
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
        }
        if (!$p) {
            return $this->fail('not_found', '论文不存在', 404);
        }
        if (!$this->hasAccess($p, (string) $this->uid(), $prof)) {
            return new JSONResponse(['error' => ['code' => 'forbidden', 'message' => '无权访问']], 403);
        }
        $fid = (string) $this->request->getParam('fileId', '');
        foreach ($p['files'] ?? [] as $f) {
            if (($f['fileId'] ?? '') === $fid && !($f['isDir'] ?? false)) {
                $path = $this->filesDir($id) . '/' . $fid;
                if (!is_file($path)) {
                    return new JSONResponse(['error' => ['code' => 'not_found', 'message' => '文件不存在']], 404);
                }
                return new StreamResponse(
                    $path,
                    200,
                    [
                        'Content-Type' => 'application/octet-stream',
                        'Content-Disposition' => 'attachment; filename*=UTF-8\'\'' . rawurlencode(basename((string) $f['path'])),
                    ]
                );
            }
        }
        return new JSONResponse(['error' => ['code' => 'not_found', 'message' => '文件不存在']], 404);
    }
}
