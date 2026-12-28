const formats = {
  ledger: '论文台账',
  files: '文件清单',
  audit: '审核记录',
  bundle: '资料包',
};

function reference({ id: paperId, version, revision }) {
  return { paperId, version, revision };
}

// Capture exactly what the administrator saw, including the revision. Never
// widen an empty selection or substitute the latest version after a refresh.
export function selectionFor(type, visible, selected) {
  if (type === 'bundle' && !selected.size) throw new Error('请先勾选已归档的论文。');
  if (!visible.length) throw new Error('当前筛选没有可导出的论文。');
  if (!selected.size) return visible.map(reference);
  const byId = new Map(visible.map((p) => [p.id, p]));
  const items = [];
  for (const [id, ref] of selected) {
    const paper = byId.get(id);
    if (!paper) throw new Error('已选论文不在当前列表中，请清空选择或调整筛选。');
    if (paper.version !== ref.version || paper.revision !== ref.revision)
      throw new Error('已选论文有更新，请重新勾选。');
    if (type === 'bundle' && paper.state !== 'archived')
      throw new Error('资料包只能包含已归档的论文，请取消勾选其他论文。');
    items.push(ref);
  }
  return items;
}

export function createExports({ api, apiBase, render, renderExport, setError, state }, { h }) {
  let sequence = 0;
  let timer;

  function toggleSelection(paper, checked) {
    if (checked) state.selected.set(paper.id, reference(paper));
    else state.selected.delete(paper.id);
    render();
  }

  function stopExportPolling() {
    ++sequence;
    clearTimeout(timer);
  }

  function exportStatusNode() {
    const job = state.exportJob;
    if (!job) return null;
    const failed = job.state === 'failed' || job.state === 'interrupted';
    const done = job.state === 'done';
    const title = formats[job.type] + ' · ' + job.count + ' 篇';
    const progress = job.processed ? '，已处理 ' + job.processed + ' 篇' : '';
    const message = done ? '已生成' : failed ? job.message : '正在生成' + progress;
    return h(
      'div',
      { class: 'lp-banner lp-export-status lp-banner-' + (failed ? 'error' : 'info'), role: 'status' },
      h('span', null, title + ' · ' + message),
      done
        ? h('a', { class: 'lp-btn lp-btn-small', href: job.downloadUrl, download: true }, '下载导出文件')
        : null,
      job.state === 'interrupted'
        ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: resumeExport }, '重新查询')
        : null,
      done || failed
        ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: dismiss }, '关闭')
        : null,
    );
  }

  function dismiss() {
    stopExportPolling();
    state.exportJob = null;
    renderExport();
  }

  function show(job) {
    state.exportJob = job;
    renderExport();
  }

  function accept(result, request, previous) {
    const id = result.id || result.exportId;
    if (!/^[a-f0-9]{32}$/.test(id) || (previous.id && previous.id !== id))
      throw new Error('导出任务编号不一致，请重新导出。');
    const status = result.state || result.status;
    if (!['queued', 'running', 'done', 'failed'].includes(status)) throw new Error('无法确认导出状态。');
    show({
      id,
      state: status,
      type: previous.type,
      count: result.count ?? previous.count,
      processed: result.processed || 0,
      downloadUrl: status === 'done' ? apiBase + '/exports/' + id + '/download' : '',
      message: status === 'failed' ? '未能生成完整文件，请重新导出。' : '',
    });
    if (status === 'queued' || status === 'running') timer = setTimeout(() => poll(request), 1500);
  }

  async function poll(request) {
    const job = state.exportJob;
    if (request !== sequence || !job?.id) return;
    try {
      const result = await api('/exports/' + job.id);
      if (request === sequence) accept(result, request, job);
    } catch {
      if (request === sequence)
        show({ ...job, state: 'interrupted', message: '暂时无法查询进度。' });
    }
  }

  function resumeExport() {
    const job = state.exportJob;
    if (!job?.id || !['queued', 'running', 'interrupted'].includes(job.state)) return;
    stopExportPolling();
    show({ ...job, state: 'running' });
    void poll(sequence);
  }

  async function startExport(type, visible) {
    let items;
    try {
      items = selectionFor(type, visible, state.selected);
    } catch (e) {
      setError(e.message);
      return;
    }
    stopExportPolling();
    const request = sequence;
    const pending = { type, state: 'queued', count: items.length };
    if (state.error) {
      state.error = '';
      render();
    }
    show(pending);
    try {
      const result = await api('/exports', { method: 'POST', body: { type, items } });
      if (request === sequence) accept(result, request, pending);
    } catch (e) {
      if (request === sequence) show({ ...pending, state: 'failed', message: e.message });
    }
  }

  return { exportStatusNode, resumeExport, startExport, stopExportPolling, toggleSelection };
}
