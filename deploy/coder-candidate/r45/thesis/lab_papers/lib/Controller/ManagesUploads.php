<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\MaterialPaths;
use OCA\LabPapers\Workflow\UploadBody;
use OCA\LabPapers\Workflow\UploadStore;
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
        $size = filter_var($this->request->getParam('size'), FILTER_VALIDATE_INT);
        if ($size === false || $size < 0) {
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
            'chunkSize' => $upload['size'] > UploadBody::MAX_CHUNK ? UploadBody::MAX_CHUNK : 1048576,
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
        $offset = filter_var($this->request->getParam('offset'), FILTER_VALIDATE_INT);
        if (!preg_match('/^[a-f0-9]{32}$/D', $uploadId) || $offset === false || $offset < 0) {
            return $this->fail('validation_failed', '分片参数无效', 400);
        }
        $store = $this->uploads($p);
        $u = $store->find($uploadId);
        if ($u === null) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        $cur = $u['offset'];
        if ($offset > $cur) {
            return $this->fail('conflict', '分片偏移不一致', 409);
        }
        $body = @file_get_contents('php://input', false, null, 0, UploadBody::MAX_CHUNK + 1);
        if ($body === false || $body === '') {
            return $this->fail('upload_failed', '未收到分片内容，请重试', 400);
        }
        if (strlen($body) > UploadBody::MAX_CHUNK || strlen($body) > $u['size'] - $offset) {
            return $this->fail('too_long', '分片超出声明大小', 409);
        }
        $file = new UploadBody($store->directory($u), $cur);
        if ($offset < $cur) {
            return $file->matches($offset, $body)
                ? $this->ok(['offset' => $cur])
                : $this->fail('conflict', '分片与已上传的内容不同，请核对原文件。', 409);
        }
        try {
            $file->append($body);
        } catch (\Throwable) {
            return $this->fail('upload_failed', '分片写入失败，请重试', 503);
        }
        $u['offset'] = $cur + strlen($body);
        if (!$store->checkpoint($u)) {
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
        if (!preg_match('/^[a-f0-9]{32}$/D', $uploadId)) {
            return $this->fail('validation_failed', '上传标识无效', 400);
        }
        $store = $this->uploads($p);
        $existing = $store->committed($uploadId);
        if ($existing !== null) {
            return $this->ok($existing);
        }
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
        try {
            $body = (new UploadBody($store->directory($u), $u['offset']))->finished();
        } catch (\UnexpectedValueException) {
            return $this->fail('chunk_gap', '分片不连续或不完整', 409);
        } catch (\Throwable) {
            return $this->fail('write_failed', '无法读取已上传的分片，请重试', 503);
        }
        $res = $this->storePath($p, $u['path'], $body, $u);
        if ($res->getStatus() === 200) {
            $this->discardUpload($store, $u);
        }
        return $res;
    }

    private function discardUpload(UploadStore $store, array $upload): bool
    {
        if (!$store->forget($upload)) {
            return false;
        }
        $this->removeTree($store->directory($upload));
        return true;
    }

    #[NoAdminRequired]
    public function cancelUpload(string $id): JSONResponse
    {
        $p = $this->editablePaper($id);
        if ($p instanceof JSONResponse) {
            return $p;
        }
        $uploadId = (string) $this->request->getParam('uploadId', '');
        if (!preg_match('/^[a-f0-9]{32}$/D', $uploadId)) {
            return $this->fail('validation_failed', '上传标识无效', 400);
        }
        $store = $this->uploads($p);
        $u = $store->find($uploadId);
        if ($u === null) {
            return $this->fail('not_found', '上传不存在', 404);
        }
        if (!$this->discardUpload($store, $u)) {
            return $this->fail('upload_failed', '无法取消上传，请重试', 503);
        }
        return $this->ok(['cancelled' => $uploadId]);
    }
}
