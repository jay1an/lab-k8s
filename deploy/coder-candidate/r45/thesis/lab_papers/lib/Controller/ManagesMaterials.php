<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\MaterialPaths;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\Response;
use OCP\AppFramework\Http\StreamResponse;

/** Draft file operations and permission-checked downloads. */
trait ManagesMaterials
{
    private function material(array $files, string $id): ?array
    {
        foreach ($files as $entry) {
            if ($entry['fileId'] === $id) {
                return $entry;
            }
        }
        return null;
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
        $p = $this->lockedPaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        if (
            ($p['owner']['uid'] ?? '') !== (string) $this->uid()
            || empty($prof['active'])
            || empty($prof['student'])
            || !in_array($p['state'] ?? '', ['draft', 'returned'], true)
        ) {
            return $this->fail('forbidden', '当前状态不可编辑文件', 403);
        }
        // Older clients omit the version. New clients always bind a file selection
        // to the active version, even if another tab creates a revision during hashing.
        if ($this->revisionPending($p)) {
            return $this->pendingRevisionResponse();
        }
        if (!$this->matchesNumber($this->request->getParam('version', $p['version']), $p['version'])) {
            return $this->fail('conflict', '论文版本已变化，请重新选择材料', 409);
        }
        return $p;
    }

    private function pendingPath(array $paper, string $path): bool
    {
        return MaterialPaths::inUse($this->uploads($paper)->pending(), $path);
    }

    #[NoAdminRequired]
    public function mkdirFile(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $path = MaterialPaths::canonical((string) $this->request->getParam('path', ''));
        if ($path === null) {
            return $this->fail('validation_failed', MaterialPaths::INVALID, 400);
        }
        if (MaterialPaths::inUse($p['files'], $path) || $this->pendingPath($p, $path)) {
            return $this->fail('exists', MaterialPaths::CONFLICT, 409);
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
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $fid = (string) $this->request->getParam('fileId', '');
        $path = MaterialPaths::canonical((string) $this->request->getParam('path', ''));
        if ($path === null) {
            return $this->fail('validation_failed', MaterialPaths::INVALID, 400);
        }
        $item = $this->material($p['files'], $fid);
        if (!$item) {
            return $this->fail('not_found', '文件不存在', 404);
        }
        $old = $item['path'];
        $source = $this->request->getParam('sourcePath');
        if ($source !== null && $source !== $old) {
            return $this->fail('conflict', '这个文件已经移动或改名，请重新核对材料。', 409);
        }
        if ($old === $path) {
            return $this->ok(['fileId' => $fid, 'path' => $path]);
        }
        if ($item['isDir'] && str_starts_with($path, $old . '/')) {
            return $this->fail('validation_failed', '不能把目录移到它自己的子目录中', 400);
        }

        if ($item['isDir'] && $this->pendingPath($p, $old)) {
            return $this->fail('upload_incomplete', '目录中还有未完成的上传，请先完成或取消上传。', 409);
        }

        // Content is keyed by fileId. Rename all path labels in one revision,
        // preserving the ordering and the IDs of every file in this subtree.
        $others = [];
        foreach ($p['files'] as $i => $entry) {
            if ($entry['fileId'] === $fid || ($item['isDir'] && str_starts_with($entry['path'], $old . '/'))) {
                $target = $path . substr($entry['path'], strlen($old));
                if (strlen($target) > 1024) {
                    return $this->fail('validation_failed', '移动后的路径过长，请缩短目录名。', 400);
                }
                $p['files'][$i]['path'] = $target;
            } else {
                $others[] = $entry;
            }
        }
        if (MaterialPaths::inUse($others, $path) || $this->pendingPath($p, $path)) {
            return $this->fail('exists', MaterialPaths::CONFLICT, 409);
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
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $fid = (string) $this->request->getParam('fileId', '');
        $item = $this->material($p['files'], $fid);
        if (!$item) {
            return $this->fail('not_found', '文件不存在', 404);
        }
        if ($item['isDir']) {
            if ($this->pendingPath($p, $item['path'])) {
                return $this->fail('upload_incomplete', '目录中还有未完成的上传，请先完成或取消上传。', 409);
            }
            foreach ($p['files'] as $entry) {
                if (str_starts_with($entry['path'], $item['path'] . '/')) {
                    return $this->fail('not_empty', '目录中还有材料，请先移出或删除其中的文件', 409);
                }
            }
        } else {
            $store = $this->uploads($p);
            $journal = $store->committedJournal($fid);
            if ($journal && !$this->discardUpload($store, $journal)) {
                return $this->fail('delete_failed', '未能清理上传记录，请重试', 503);
            }
        }
        $p['files'] = array_values(array_filter($p['files'], fn($entry) => $entry['fileId'] !== $fid));
        $p['revision'] = (int) $p['revision'] + 1;
        $p['updatedAt'] = gmdate('c');
        $this->history($p, 'delete');
        $this->savePaper($p);
        if (!$item['isDir']) {
            @unlink($this->filesDir($id) . '/' . $fid);
        }
        return $this->ok(['deleted' => $fid]);
    }

    #[NoAdminRequired]
    public function importFile(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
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
            $path = MaterialPaths::canonical((string) $this->request->getParam('path', $name));
            if ($path === null) {
                return $this->fail('validation_failed', MaterialPaths::INVALID, 400);
            }
            if (MaterialPaths::inUse($p['files'], $path) || $this->pendingPath($p, $path)) {
                return $this->fail('exists', MaterialPaths::CONFLICT, 409);
            }
            $size = $node->getSize();
        } catch (\Throwable) {
            return $this->fail('forbidden', '文件不可读', 403);
        }
        $tmp = $this->archive->root() . '/uploads/.import-' . bin2hex(random_bytes(6));
        @mkdir($this->archive->root() . '/uploads', 0770, true);
        $in = $out = null;
        try {
            $in = $node->fopen('rb');
            $out = fopen($tmp, 'wb');
            $written = $in && $out ? stream_copy_to_stream($in, $out) : false;
            if ($written === false || ($size >= 0 && $written !== $size) || !fflush($out)) {
                throw new \RuntimeException('incomplete import');
            }
        } catch (\Throwable) {
            @unlink($tmp);
            return $this->fail('write_failed', '文件未能完整导入，请重试', 503);
        } finally {
            if (is_resource($in)) {
                fclose($in);
            }
            if (is_resource($out)) {
                fclose($out);
            }
        }
        try {
            return $this->storePath($p, $path, $tmp);
        } finally {
            @unlink($tmp);
        }
    }

    private function storePath(array $p, string $path, string $tmp, ?array $upload = null): JSONResponse
    {
        if (MaterialPaths::inUse($p['files'], $path)) {
            return $this->fail('exists', MaterialPaths::CONFLICT, 409);
        }
        $expectedSize = $upload['size'] ?? filesize($tmp);
        $fid = $upload ? $this->uploads($p)->materialId($upload['uploadId']) : bin2hex(random_bytes(8));
        $dir = $this->filesDir($p['id']);
        $dst = $dir . '/' . $fid;
        if (!is_dir($dir) && !@mkdir($dir, 0770, true) && !is_dir($dir)) {
            return $this->fail('write_failed', '文件写入失败', 503);
        }
        // Keep the original retryable until the metadata commit. On a filesystem
        // with hard links this costs no second copy. The NAS receiver later gets
        // an independent, verified copy. It never reads this draft directory.
        $created = @link($tmp, $dst);
        if (!$created && !file_exists($dst) && !is_link($dst)) {
            if (!@copy($tmp, $dst)) {
                @unlink($dst);
                return $this->fail('write_failed', '文件写入失败', 503);
            }
            $created = true;
        }
        if (!is_file($dst) || is_link($dst)) {
            return $this->fail('write_failed', '无法保存材料，请重试', 503);
        }
        $size = filesize($dst);
        $sha = hash_file('sha256', $dst);
        // A previous interrupted commit may have published only the bytes.
        if (
            $size === false || $size !== $expectedSize || $sha === false
            || (!$created && (!$upload || hash_file('sha256', $tmp) !== $sha))
        ) {
            if ($created) {
                @unlink($dst);
            }
            return $this->fail('write_failed', '材料未能完整写入，请重试', 503);
        }
        if ($upload && $upload['sha256'] !== '' && $sha !== $upload['sha256']) {
            if ($created) {
                @unlink($dst);
            }
            return $this->fail('checksum_mismatch', '上传摘要不一致', 409);
        }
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
        try {
            $this->history($p, $upload ? 'complete' : 'import');
            $this->savePaper($p);
        } catch (\Throwable) {
            $current = $this->load($p['id']);
            if ($current && $this->material($current['files'], $fid) === $entry) {
                return $this->ok($entry);
            }
            if ($current && $created) {
                @unlink($dst);
            }
            return $this->fail('write_failed', '未能保存材料记录，请重试', 503);
        }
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
