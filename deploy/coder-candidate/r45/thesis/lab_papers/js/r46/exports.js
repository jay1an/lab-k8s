export function createExports({ api, render, setError, state }, { h }) {
  function stopExportPolling() {
    if (state.exportTimer) {
      clearTimeout(state.exportTimer);
      state.exportTimer = null;
    }
  }

  function safeDownloadUrl(url) {
    if (!url) return '';
    try {
      const parsed = new URL(url, window.location.origin);
      if (parsed.origin !== window.location.origin) return '';
      if (!parsed.pathname.startsWith('/')) return '';
      return url;
    } catch {
      return '';
    }
  }

  function exportStatusNode() {
    const job = state.exportJob;
    if (!job) return null;
    const url = safeDownloadUrl(job.downloadUrl);
    return h(
      'div',
      { class: 'lp-banner lp-banner-' + (job.state === 'failed' ? 'error' : 'info'), role: 'status' },
      '导出状态：' + job.state + ' · 共 ' + (job.count ?? '未知') + ' 项 · 已处理 ' + (job.processed ?? 0),
      job.message ? ' · ' + job.message : '',
      url && job.state === 'done'
        ? h('a', { class: 'lp-btn lp-btn-small', href: url, download: 'lab-papers-export' }, '下载导出文件')
        : null,
    );
  }

  async function pollExport(id) {
    try {
      const job = await api('/exports/' + encodeURIComponent(id));
      state.exportJob = {
        id,
        state: job.state || job.status || 'running',
        count: job.count,
        processed: job.processed,
        downloadUrl: job.downloadUrl || '',
        message: job.message || '',
      };
      render();
      if (['done', 'failed'].includes(state.exportJob.state)) {
        stopExportPolling();
        return;
      }
      state.exportTimer = setTimeout(() => {
        void pollExport(id);
      }, 2000);
    } catch (e) {
      stopExportPolling();
      state.exportJob = { ...(state.exportJob || {}), id, state: 'failed', message: e.message };
      render();
    }
  }

  async function startExport(type) {
    stopExportPolling();
    if (type === 'bundle' && !state.selected.length) {
      setError('请先勾选要导出的论文');
      return;
    }
    if (type === 'bundle' && state.selected.some((id) => !state.papers.find((p) => p.id === id))) {
      setError('列表已更新，请重新选择论文');
      return;
    }
    const items = state.selected.map((id) => {
      const p = state.papers.find((x) => x.id === id);
      return { paperId: id, version: p && p.version ? p.version : 1 };
    });
    const body = {
      type,
      scope: state.scope,
      search: state.search,
      year: state.year ? Number(state.year) : null,
      publicationStatus: state.publication || null,
      workflow: state.workflow || null,
      status: state.workflow || null,
      title: state.search || null,
      items: type === 'bundle' ? items : [],
    };
    try {
      const created = await api('/exports', { method: 'POST', body });
      const id = created.id || created.exportId;
      if (!id) throw new Error('导出任务缺少编号');
      state.exportJob = {
        id,
        state: created.state || created.status || 'queued',
        count: created.count,
        processed: created.processed || 0,
        downloadUrl: created.downloadUrl || '',
        message: created.message || '',
      };
      render();
      if (['done', 'failed'].includes(state.exportJob.state)) return;
      state.exportTimer = setTimeout(() => {
        void pollExport(id);
      }, 1000);
    } catch (e) {
      setError(e.message);
    }
  }

  return { exportStatusNode, startExport, stopExportPolling };
}
