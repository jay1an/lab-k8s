<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\UploadStore;
use OCA\LabPapers\Workflow\MaterialPaths;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\JSONResponse;

/** All writes first check ownership, lock the selected paper and reload its state. */
trait ManagesUploads
{
    private function uploads(array $paper): UploadStore
    {
        return new UploadStore($this->archive->root(), $paper);
    }

    #[NoAdminRequired]
    public function initUpload(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $path = MaterialPaths::canonical((string) $this->request->getParam('path', ''));
        if ($path === null) {
            return $this->fail('validation_failed', MaterialPaths::INVALID, 400);
        }
        if (MaterialPaths::inUse($p['files'], $path)) {
            return $this->fail('exists', MaterialPaths::CONFLICT, 409);
        }
        $size = (int) $this->request->getParam('size', 0);
        if ($size < 0) {
            return $this->fail('validation_failed', '大小无效', 400);
        }
        $sha = (string) $this->request->getParam('sha256', '');
        if ($sha !== '' && !preg_match('/^[a-f0-9]{64}$/D', $sha)) {
            return $this->fail('validation_failed', '文件摘要无效', 400);
        }
        $store = $this->uploads($p);
        $pending = iterator_to_array($store->pending(), false);
        foreach ($pending as $u) {
            if ($u['path'] !== $path) {
                continue;
            }
            if ($u['size'] !== $size || $u['sha256'] !== $sha) {
                return $this->fail('exists', '同名文件正在上传，请先续传或放弃', 409);
            }
            return $this->uploadProgress($u);
        }
        if (MaterialPaths::inUse($pending, $path)) {
            return $this->fail('exists', '同名材料正在上传，请先续传或取消。', 409);
        }
        $u = $store->create($path, $size, $sha);
        return $u === null
            ? $this->fail('upload_failed', '无法登记上传，请稍后重试', 503)
            : $this->uploadProgress($u);
    }

    private function uploadProgress(array $upload): JSONResponse
    {
        return $this->ok([
            'uploadId' => $upload['uploadId'],
            'chunkSize' => 1048576,
            'offset' => $upload['offset'],
        ]);
    }

    #[NoAdminRequired]
    public function chunk(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $uploadId = (string) $this->request->getParam('uploadId', '');
        $offset = (int) $this->request->getParam('offset', -1);
        if (!preg_match('/^[a-f0-9]{32}$/', $uploadId) || $offset < 0) {
            return $this->fail('validation_failed', '分片参数无效', 400);
        }
        $store = $this->uploads($p);
        $u = $store->find($uploadId);
        if ($u === null) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        $cur = (int) $u['offset'];
        $part = $store->directory($u) . '/part-' . sprintf('%08d', $offset);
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
        $ok = $written && feof($in) && fflush($out);
        fclose($in);
        fclose($out);
        if (!$ok) {
            @unlink($part);
            return $this->fail('upload_failed', '分片写入失败', 503);
        }
        if ($cur + (int) $written > (int) $u['size']) {
            @unlink($part);
            return $this->fail('too_long', '分片超出声明大小', 409);
        }
        $u['offset'] = $cur + (int) $written;
        if (!$store->checkpoint($u)) {
            @unlink($part);
            return $this->fail('upload_failed', '无法保存上传进度，请重试', 503);
        }
        return $this->ok(['offset' => $u['offset']]);
    }

    #[NoAdminRequired]
    public function complete(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $uploadId = (string) $this->request->getParam('uploadId', '');
        $store = $this->uploads($p);
        $u = $store->find($uploadId);
        if ($u === null) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        if ((int) $u['offset'] !== (int) $u['size']) {
            return $this->fail('incomplete', '上传尚未完成', 409);
        }
        if (MaterialPaths::canonical($u['path']) !== $u['path']) {
            return $this->fail('validation_failed', MaterialPaths::INVALID, 400);
        }
        $parts = [];
        foreach (glob($store->directory($u) . '/part-*') ?: [] as $part) {
            if (preg_match('/^part-(\d+)$/', basename($part), $m)) {
                $parts[(int) $m[1]] = $part;
            }
        }
        ksort($parts);
        $combined = $store->directory($u) . '/combined';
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
        if ($res->getStatus() === 200 && $store->forget($u)) {
            $this->removeTree($store->directory($u));
        }
        return $res;
    }

    #[NoAdminRequired]
    public function cancelUpload(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $uploadId = (string) $this->request->getParam('uploadId', '');
        if (!preg_match('/^[a-f0-9]{32}$/', $uploadId)) {
            return $this->fail('validation_failed', '上传标识无效', 400);
        }
        $store = $this->uploads($p);
        $u = $store->find($uploadId);
        if ($u === null) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        if (!$store->forget($u)) {
            return $this->fail('upload_failed', '无法取消上传，请重试', 503);
        }
        $this->removeTree($store->directory($u));
        return $this->ok(['cancelled' => $uploadId]);
    }
}
