// One transfer has a fixed draft version, destination and digest. Retries
// negotiate the current server offset even after a lost chunk response.
function sameVersion(paper, item) {
  return paper?.id === item.paperId && paper.version === item.version;
}

export function pendingRecord(paper, item) {
  if (!sameVersion(paper, item)) return;
  return paper.pendingUploads?.find(
    (r) =>
      r.path === item.targetPath &&
      r.size === item.size &&
      (r.sha256 || '') === (item.sha256 || '') &&
      (!item.uploadId || r.uploadId === item.uploadId),
  );
}

export function createTransfers({ api }, { canWrite }, { runOwnFileMutation }, journal, { sha256Hex }) {
  const path = (item) => '/papers/' + encodeURIComponent(item.paperId);

  async function current(item) {
    const paper = await api(path(item));
    if (!sameVersion(paper, item)) throw new Error('论文版本已变化，请重新选择材料');
    return paper;
  }

  async function register(item) {
    const result = await api(path(item) + '/files/init', {
      method: 'POST',
      body: { path: item.targetPath, size: item.size, sha256: item.sha256, version: item.version },
    });
    if (
      !/^[a-f0-9]{32}$/.test(result?.uploadId) ||
      !Number.isSafeInteger(result.chunkSize) ||
      result.chunkSize < 1 ||
      !Number.isSafeInteger(result.offset) ||
      result.offset < 0 ||
      result.offset > item.size
    ) {
      throw new Error('无法确认续传位置，请重试');
    }
    item.uploadId = result.uploadId;
    item.offset = result.offset;
    journal.persistItem(item);
    return result.chunkSize;
  }

  async function sendChunks(item, chunkSize, progress) {
    const endpoint = path(item) + '/files/chunk?uploadId=' + encodeURIComponent(item.uploadId);
    while (item.offset < item.size) {
      const end = Math.min(item.offset + chunkSize, item.size);
      const response = await api(endpoint + '&offset=' + item.offset, {
        method: 'POST',
        body: item.file.slice(item.offset, end),
      });
      if (response?.offset !== end) throw new Error('上传位置不一致，请重试');
      item.offset = end;
      progress('uploading', '已上传 ' + Math.round((end / item.size) * 100) + '%');
    }
  }

  async function complete(item) {
    try {
      const saved = await api(path(item) + '/files/complete', {
        method: 'POST',
        body: { uploadId: item.uploadId },
      });
      if (!journal.fileInPaper({ id: item.paperId, version: item.version, files: [saved] }, item)) {
        throw new Error('未能确认已保存的文件');
      }
    } catch (error) {
      // The server may have committed even though the response never arrived.
      const after = await current(item).catch(() => null);
      if (!journal.fileInPaper(after, item) || pendingRecord(after, item)) throw error;
    }
  }

  async function transfer(item, progress) {
    progress('hashing', '正在核对文件');
    const digest = await sha256Hex(item.file);
    if (item.sha256 && digest !== item.sha256) {
      throw Object.assign(new Error('内容与上次选择的文件不同，请选择原文件'), { code: 'identity_mismatch' });
    }
    item.sha256 = digest;
    journal.persistItem(item);

    const paper = await current(item);
    if (journal.fileInPaper(paper, item) && !pendingRecord(paper, item)) return;
    if (!canWrite(paper)) throw new Error('当前版本已锁定');
    progress('registering', '准备上传');
    const chunkSize = await register(item);
    progress('uploading', '上传中');
    await sendChunks(item, chunkSize, progress);
    progress('verifying', '校验中');
    await runOwnFileMutation(paper, () => complete(item));
  }

  async function cancel(item) {
    // Registration might have succeeded with no response. Cancel only an exact
    // match in this paper, never a file at the same path with another digest.
    let id = item.uploadId;
    if (!id && item.sha256) id = pendingRecord(await current(item), item)?.uploadId;
    if (!id) return;
    try {
      await api(path(item) + '/files/cancel', { method: 'POST', body: { uploadId: id } });
    } catch (error) {
      if (error.status !== 404) throw error;
    }
  }

  return { transfer, cancel, pendingRecord, sameVersion };
}
