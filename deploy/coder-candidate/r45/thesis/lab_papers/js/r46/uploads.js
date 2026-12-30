// Keep a single concurrency budget across all papers open in this tab.
// Each picker and transfer captures its original paper version and category.
const MAX_TRANSFERS = 2;
const retryable = (phase) => phase === 'failed' || phase === 'needs-file';
const queueKey = (p) => p.id + ':' + p.version;

export function createUploads(
  { state, render, setError, reportProgress },
  { canWrite },
  { uploadTarget },
  journal,
  { transfer, cancel, pendingRecord, sameVersion },
  { selectedFiles, droppedFiles },
  { choose },
) {
  const uploadQueues = new Map();
  const jobs = [];
  let running = 0;
  let restoring = null;

  function pendingUploads(p) {
    return uploadQueues.get(queueKey(p)) || [];
  }

  function queue(p) {
    const key = queueKey(p);
    if (!uploadQueues.has(key)) uploadQueues.set(key, []);
    return uploadQueues.get(key);
  }

  function hasAnyPendingUploads() {
    return uploadQueues.size > 0;
  }

  function redraw(item) {
    if (sameVersion(state.detail, item)) render();
  }

  function forget(item) {
    item.file = null;
    if (sameVersion(state.detail, item) && item.uploadId && state.detail.pendingUploads) {
      state.detail.pendingUploads = state.detail.pendingUploads.filter((r) => r.uploadId !== item.uploadId);
    }
    const key = item.paperId + ':' + item.version;
    const list = uploadQueues.get(key);
    const index = list?.indexOf(item);
    if (index >= 0) list.splice(index, 1);
    if (!list?.length) uploadQueues.delete(key);
    journal.removePersisted(item.id);
  }

  function hydrateUploads(paper) {
    if (!canWrite(paper)) return;
    const pending = paper.pendingUploads || [];
    const list = pendingUploads(paper);
    const records = journal.recordsFor(paper);

    // Another tab can finish or cancel the transfer. Never discard a selection
    // while this tab is hashing, sending, or awaiting a completion acknowledgement.
    function resolved(item) {
      if (pendingRecord(paper, item)) return false;
      return (
        journal.fileInPaper(paper, item) ||
        (item.uploadId &&
          Array.isArray(paper.pendingUploads) &&
          !pending.some((record) => record.uploadId === item.uploadId))
      );
    }
    for (const item of [...list]) {
      if (retryable(item.phase) && resolved(item)) forget(item);
    }
    function restore(record) {
      queue(paper).push({
        id: record.id,
        paperId: paper.id,
        version: paper.version,
        targetPath: record.targetPath,
        name: record.targetPath.split('/').pop(),
        size: record.size,
        sha256: record.sha256,
        uploadId: record.uploadId,
        phase: 'needs-file',
        status: '待恢复，请重新选择原文件',
        file: null,
      });
    }
    for (const record of records) {
      if (list.some((item) => item.id === record.id)) continue;
      if (resolved(record)) {
        journal.removePersisted(record.id);
        continue;
      }
      restore(record);
    }
    for (const remote of pending) {
      const item = pendingUploads(paper).find((i) => pendingRecord(paper, i) === remote);
      if (item) {
        item.uploadId = remote.uploadId;
      } else {
        restore({
          id: crypto.randomUUID(),
          targetPath: remote.path,
          size: remote.size,
          sha256: remote.sha256,
          uploadId: remote.uploadId,
        });
      }
    }
  }

  async function send(item) {
    function progress(phase, status) {
      if (item.phase === phase && item.status === status) return;
      item.phase = phase;
      item.status = status;
      if (sameVersion(state.detail, item)) reportProgress(item);
    }
    try {
      await transfer(item, progress);
      forget(item);
    } catch (error) {
      if (error.code === 'identity_mismatch') {
        item.file = null;
        item.phase = 'needs-file';
        item.status = error.message;
      } else {
        item.phase = 'failed';
        item.status = '上传失败，' + error.message;
      }
      journal.persistItem(item);
    }
    redraw(item);
  }

  function pump() {
    while (running < MAX_TRANSFERS && jobs.length) {
      const { item, resolve, reject } = jobs.shift();
      running++;
      send(item)
        .then(resolve, reject)
        .finally(() => {
          running--;
          pump();
        });
    }
  }

  function schedule(item) {
    item.phase = 'queued';
    item.status = '排队中';
    journal.persistItem(item);
    const done = new Promise((resolve, reject) => jobs.push({ item, resolve, reject }));
    pump();
    return done;
  }

  function currentTarget(paper, target) {
    const w = state.wizard;
    return (
      state.detail?.id === paper.id &&
      state.detail.version === paper.version &&
      canWrite(state.detail) &&
      uploadTarget(state.detail) === target &&
      (!w ||
        (state.dialogKind === 'wizard' &&
          w.step === 2 &&
          w.paperId === paper.id &&
          w.version === paper.version &&
          !w.busy &&
          !w.conflict))
    );
  }

  function selectUploads(paper, target, entries) {
    if (!entries.length) return;
    const moved = () => setError('论文或材料类别已切换，请重新选择文件');
    if (!currentTarget(paper, target)) return moved();
    const start = (batch) => (currentTarget(paper, target) ? enqueue(paper, target, batch) : moved());
    if (pendingUploads(paper).length) return start(entries);
    return choose(paper, target, entries, start);
  }

  function enqueue(paper, target, entries) {
    const paths = new Map(pendingUploads(paper).map((item) => [item.targetPath, item]));
    const added = [];
    let skipped = 0;
    for (const { path, file, category = target } of entries) {
      const targetPath = (
        category && !path.startsWith(category + '/') ? category + '/' + path : path
      ).normalize('NFC');
      const name = file.name.normalize('NFC');
      let item = paths.get(targetPath);
      if (item) {
        if (!retryable(item.phase) || file.size !== item.size || name !== item.name.normalize('NFC')) {
          skipped++;
          continue;
        }
      } else {
        item = {
          id: crypto.randomUUID(),
          paperId: paper.id,
          version: paper.version,
          targetPath,
          name,
          size: file.size,
          sha256: null,
          uploadId: null,
        };
        queue(paper).push(item);
        paths.set(targetPath, item);
      }
      item.file = file;
      item.phase = 'queued';
      added.push(item);
    }
    if (skipped) setError('已有 ' + skipped + ' 个同名文件等待上传，请先处理或改名。');
    const result = Promise.all(added.map(schedule));
    render();
    return result;
  }

  function handleInput(input, directory) {
    const paper = state.detail;
    if (!canWrite(paper)) return setError('当前材料只读');
    return selectUploads(paper, uploadTarget(paper), selectedFiles(input, directory));
  }

  async function handleDrop(transfer) {
    const paper = state.detail;
    if (!canWrite(paper)) return setError('当前材料只读');
    const target = uploadTarget(paper);
    const editor = state.wizard;
    let entries;
    try {
      entries = await droppedFiles(transfer);
    } catch {
      setError('无法读取拖入的文件夹，请检查文件后重试');
      return;
    }
    if (editor !== state.wizard) return setError('论文或材料类别已切换，请重新选择文件');
    return selectUploads(paper, target, entries);
  }

  function chooseRestore(item, inputId) {
    const input = document.getElementById(inputId || 'lp-restore-input');
    if (!(input instanceof HTMLInputElement)) return setError('当前无法选择文件');
    restoring = item;
    input.value = '';
    input.click();
  }

  function handleRestoreInput(input) {
    const item = restoring;
    restoring = null;
    const file = input.files?.[0];
    input.value = '';
    if (!item || !file || item.phase !== 'needs-file') return;
    if (
      !sameVersion(state.detail, item) ||
      !canWrite(state.detail) ||
      !pendingUploads(state.detail).includes(item)
    )
      return setError('请回到原论文，再选择文件');
    if (file.name.normalize('NFC') !== item.name.normalize('NFC') || file.size !== item.size) {
      item.status = '文件名或大小不符，请选择原文件';
      redraw(item);
      return;
    }
    item.file = file;
    const done = schedule(item);
    redraw(item);
    return done;
  }

  function retryUpload(item) {
    if (
      item.phase !== 'failed' ||
      !sameVersion(state.detail, item) ||
      !canWrite(state.detail) ||
      !pendingUploads(state.detail).includes(item)
    )
      return;
    const result = schedule(item);
    redraw(item);
    return result;
  }

  async function abandonUpload(item) {
    if (
      !retryable(item.phase) ||
      !sameVersion(state.detail, item) ||
      !pendingUploads(state.detail).includes(item)
    )
      return;
    if (!window.confirm('放弃上传“' + item.targetPath + '”？已上传的分片会被清除。')) return;
    const phase = item.phase;
    item.phase = 'cancelling';
    item.status = '正在取消';
    redraw(item);
    try {
      await cancel(item);
      forget(item);
    } catch (error) {
      item.phase = phase;
      item.status = '未能放弃上传，' + error.message;
    }
    redraw(item);
  }

  function submitBlocker(p) {
    const pending = pendingUploads(p);
    if (!pending.length) return '';
    const retry = pending.filter((item) => retryable(item.phase)).length;
    if (retry) return '还有 ' + retry + ' 个文件需要处理，请重试、重新选择原文件或放弃。';
    return '还有 ' + pending.length + ' 个文件正在上传，完成后即可继续。';
  }

  return {
    abandonUpload,
    chooseRestore,
    handleDrop,
    handleInput,
    handleRestoreInput,
    hasAnyPendingUploads,
    hydrateUploads,
    pendingUploads,
    retryUpload,
    submitBlocker,
  };
}
