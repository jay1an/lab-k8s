/* OCA\LabPapers R46 workspace UI. All server data is rendered with textContent. */
(function () {
  'use strict';

  const root = document.getElementById('lab-papers-r46');
  if (!root) return;

  const apiBase = (root.dataset.apiBase || '').replace(/\/$/, '');
  const requestToken = root.dataset.requestToken || '';
  const state = {
    profile: null,
    advisors: [],
    capabilities: {},
    papers: [],
    detail: null,
    scope: 'mine',
    search: '',
    year: '',
    publication: '',
    workflow: '',
    loading: false,
    error: '',
    people: [],
    peopleNext: null,
    peopleTotal: 0,
    directoryQuery: '',
    uploadTarget: '01-论文材料',
    exportJob: null,
    exportTimer: null,
    selected: [],
    davSource: 'personal',
    davPath: 'Documents',
    davEntries: [],
    davFailures: [],
    uploads: [],
  };

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === 'class') node.className = value;
        else if (key === 'text') node.textContent = value;
        else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2).toLowerCase(), value);
        else if (key === 'dataset') Object.assign(node.dataset, value);
        else node.setAttribute(key, value === true ? '' : String(value));
      }
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function label(value, map) { return map[value] || value || '未知'; }
  const PUBLICATION = {
    planned: '准备投稿', submitted: '已投稿', accepted: '已录用', published: '已发表', withdrawn: '已撤稿/终止',
  };
  const WORKFLOW = {
    draft: '草稿', review: '待审核', returned: '已退回', queued: '待接收', archived: '已归档', failed: '归档失败',
  };
  const TEMPLATE_FOLDERS = ['01-论文材料', '02-原始数据', '03-处理后数据', '04-实验代码', '05-模型与参数', '06-实验结果', '07-投稿与录用材料', '08-其他材料'];
  const BACKUP = {
    unknown: '备份状态未确认', none: '尚无备份记录', pending: '备份进行中', success: '备份已确认', failed: '备份失败', stale: '备份记录过期',
  };

  async function api(path, options) {
    const opts = options || {};
    const init = { method: opts.method || 'GET', credentials: 'same-origin', headers: {} };
    if (requestToken) init.headers.requesttoken = requestToken;
    if (opts.body instanceof Blob) { init.body = opts.body; init.headers['Content-Type'] = 'application/octet-stream'; }
    else if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    const res = await fetch(apiBase + path, init);
    const text = await res.text();
    let body = null;
    try { body = text ? JSON.parse(text) : null; } catch { body = null; }
    if (!res.ok) {
      const message = body && body.error && body.error.message ? body.error.message : '请求失败，请稍后重试';
      const err = new Error(message); err.status = res.status; err.code = body && body.error ? body.error.code : ''; throw err;
    }
    return body && Object.prototype.hasOwnProperty.call(body, 'data') ? body.data : body;
  }

  function setError(message) { state.error = message || ''; render(); }

  function statusLine(paper) {
    return h('div', { class: 'lp-statuses' },
      h('span', { class: 'lp-chip' }, '发表：' + label(paper.publicationStatus, PUBLICATION)),
      h('span', { class: 'lp-chip lp-chip-state' }, '流程：' + label(paper.state, WORKFLOW)),
      h('span', { class: 'lp-chip lp-chip-backup' }, label(paper.backupStatus, BACKUP))
    );
  }

  function renderHeader() {
    const p = state.profile || {};
    const missingName = !p.named || (state.advisors || []).some((a) => !a.name);
    return h('header', { class: 'lp-header' },
      h('div', null,
        h('h1', null, '论文归档'),
        h('p', { class: 'lp-subtitle' }, '按发表年份管理已发表的小论文；草稿仅在本人空间，提交后由教师确认。')
      ),
      h('div', { class: 'lp-header-actions' },
        p.student && (state.capabilities.create !== false) ? h('button', { type: 'button', class: 'lp-btn lp-btn-primary', onclick: openCreate }, '新建论文') : null,
        state.capabilities.export ? h('button', { type: 'button', class: 'lp-btn', onclick: () => startExport('ledger') }, '导出台账') : null,
        state.capabilities.export ? h('button', { type: 'button', class: 'lp-btn', onclick: () => startExport('audit') }, '审核记录') : null,
        state.capabilities.export ? h('button', { type: 'button', class: 'lp-btn', onclick: () => startExport('files') }, '文件清单') : null,
        state.capabilities.export ? h('button', { type: 'button', class: 'lp-btn', onclick: () => startExport('bundle') }, '批量资料包') : null
      ),
      missingName ? h('div', { class: 'lp-banner lp-banner-warn', role: 'status' }, '姓名资料不完整：草稿可继续编辑，正式送审前请先在账号目录补齐提交人和导师姓名。') : null,
      state.error ? h('div', { class: 'lp-banner lp-banner-error', role: 'alert' }, state.error) : null,
      h('div', { class: 'lp-banner lp-banner-info' }, 'Documents 是个人 Nextcloud 空间；草稿、审核快照和正式档案在独立的私有空间，不需要手工新建目录。')
    );
  }

  function scopeTabs() {
    const p = state.profile || {};
    const tabs = [{ id: 'mine', label: '我的论文' }];
    if (p.teacher || p.admin || state.capabilities.review) tabs.push({ id: 'review', label: '待我审核' });
    if (p.teacher || p.admin || state.capabilities.manage) tabs.push({ id: 'all', label: '档案库' });
    if (p.admin || state.capabilities.directory) tabs.push({ id: 'people', label: '师生管理' });
    return h('nav', { class: 'lp-tabs', 'aria-label': '论文范围' }, tabs.map((tab) =>
      h('button', { type: 'button', class: 'lp-tab' + (state.scope === tab.id ? ' lp-tab-active' : ''), 'aria-pressed': String(state.scope === tab.id), onclick: () => switchScope(tab.id) }, tab.label)
    ));
  }

  function filters() {
    const years = Array.from(new Set(state.papers.map((p) => (p.publishedAt || '').slice(0, 4)).filter(Boolean))).sort().reverse();
    const states = Object.keys(WORKFLOW);
    const pubs = Object.keys(PUBLICATION);
    // Build explicitly to keep selected values while state changes.
    const yearSelect = h('select', { onchange: (e) => { state.year = e.target.value; refresh(); } });
    yearSelect.append(h('option', { value: '' }, '全部年份'));
    years.forEach((y) => { const o = h('option', { value: y }, y); o.selected = state.year === y; yearSelect.append(o); });
    const stateSelect = h('select', { onchange: (e) => { state.workflow = e.target.value; refresh(); } });
    stateSelect.append(h('option', { value: '' }, '全部流程'));
    states.forEach((s) => { const o = h('option', { value: s }, WORKFLOW[s]); o.selected = state.workflow === s; stateSelect.append(o); });
    const pubSelect = h('select', { onchange: (e) => { state.publication = e.target.value; refresh(); } });
    pubSelect.append(h('option', { value: '' }, '全部发表状态'));
    pubs.forEach((s) => { const o = h('option', { value: s }, PUBLICATION[s]); o.selected = state.publication === s; pubSelect.append(o); });
    return h('div', { class: 'lp-filters' },
      h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '年份'), yearSelect),
      h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '流程'), stateSelect),
      h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '发表'), pubSelect),
      h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '搜索'),
        h('input', { type: 'search', placeholder: '标题或作者', value: state.search, oninput: (e) => { state.search = e.target.value; renderList(); } })
      ),
      h('span', { class: 'lp-count' }, '共 ' + state.papers.length + ' 篇')
    );
  }

  function filteredPapers() {
    const q = state.search.trim().toLowerCase();
    return state.papers.filter((p) => {
      if (state.year && (p.publishedAt || '').slice(0, 4) !== state.year) return false;
      if (state.workflow && p.state !== state.workflow) return false;
      if (state.publication && p.publicationStatus !== state.publication) return false;
      if (q && !(String(p.title || '') + ' ' + String(p.authors || '')).toLowerCase().includes(q)) return false;
      return true;
    });
  }

  function listNode() {
    const papers = filteredPapers();
    if (!papers.length) return h('div', { class: 'lp-empty' }, '没有符合条件的论文。可调整筛选或新建草稿。');
    return h('ul', { class: 'lp-list' }, papers.map((p) => h('li', null,
      state.capabilities.export ? h('input', { type: 'checkbox', 'aria-label': '选择 ' + (p.title || '论文'), checked: state.selected.includes(p.id) ? true : undefined, onchange: (e) => { if (e.target.checked) { if (!state.selected.includes(p.id)) state.selected.push(p.id); } else state.selected = state.selected.filter((id) => id !== p.id); render(); } }) : null,
      h('button', { type: 'button', class: 'lp-item' + (state.detail && state.detail.id === p.id ? ' lp-item-active' : ''), onclick: () => selectPaper(p.id) },
        h('span', { class: 'lp-item-title' }, p.title || '未命名论文'),
        h('span', { class: 'lp-item-meta' }, [p.owner && p.owner.name, (p.publishedAt || '').slice(0, 4), WORKFLOW[p.state] || p.state].filter(Boolean).join(' · ')),
        h('span', { class: 'lp-item-flags' }, [p.number || '', p.publicationStatus ? PUBLICATION[p.publicationStatus] || p.publicationStatus : ''].filter(Boolean).join(' · '))
      )
    )));
  }

  function editable(p) {
    return Array.isArray(p.actions) && p.actions.some((a) => (typeof a === 'string' ? a : a.name) === 'save');
  }

  function advisorChoices(currentUid) {
    const map = new Map();
    const add = (a) => { if (a && a.uid) map.set(a.uid, a); };
    (state.advisors || []).forEach(add);
    (state.people || []).forEach((row) => {
      if (row.teacher || row.student === false) add(row);
      (row.advisors || []).forEach(add);
    });
    if (currentUid && !map.has(currentUid)) map.set(currentUid, { uid: currentUid, name: '当前导师（姓名待确认）', login: currentUid });
    return Array.from(map.values());
  }

  function advisorSelect(currentUid) {
    return h('select', { name: 'advisorUid', required: true }, advisorChoices(currentUid).map((a) =>
      h('option', { value: a.uid, selected: a.uid === currentUid ? true : undefined }, (a.name || '姓名待补') + '（' + (a.login || a.uid) + '）')
    ));
  }

  function editForm(p) {
    const statusOptions = Object.entries(PUBLICATION);
    const year = p.year || Number(String(p.publishedAt || '').slice(0, 4)) || new Date().getFullYear();
    const pub = h('select', { name: 'publicationStatus' }, statusOptions.map(([v, t]) => { const o = h('option', { value: v }, t); o.selected = p.publicationStatus === v; return o; }));
    return h('form', { id: 'lp-edit-form', class: 'lp-form lp-edit', onsubmit: (e) => { e.preventDefault(); runAction('save'); } },
      h('label', null, '标题 *', h('input', { name: 'title', required: true, value: p.title || '' })),
      h('label', null, '全部作者 *（逗号或换行分隔）', h('input', { name: 'authors', required: true, value: (p.authors || []).join('，') })),
      h('label', null, '审核导师 *', advisorSelect(p.advisor && p.advisor.uid)),
      h('label', null, '发表状态 *', pub),
      h('label', null, '发表年份', h('input', { name: 'year', type: 'number', min: '1900', max: String(new Date().getFullYear()), value: String(year) })),
      h('label', null, '发表日期', h('input', { name: 'publishedAt', type: 'date', value: (p.publishedAt || '').slice(0, 10) })),
      h('label', null, '刊物/会议', h('input', { name: 'venue', value: p.venue || '' })),
      h('label', null, 'DOI', h('input', { name: 'doi', value: p.doi || '' })),
      h('label', null, '项目编号', h('input', { name: 'project', value: p.project || '' })),
      h('label', null, '缺项说明（每行一项）', h('textarea', { name: 'missingReasons', rows: '2' }, (p.missingReasons || []).join('\n'))),
      h('label', null, '备注（独立字段）', h('textarea', { name: 'notes', rows: '3' }, p.notes || ''))
    );
  }

  function detailNode() {
    if (!state.detail) return h('div', { class: 'lp-empty' }, '选择左侧论文查看详情、文件与审核历史。');
    const p = state.detail;
    const advisor = p.advisor || {};
    const actions = Array.isArray(p.actions) ? p.actions : [];
    const actionButton = (name, text, primary) => {
      if (!actions.some((a) => (typeof a === 'string' ? a : a.name) === name)) return null;
      return h('button', { type: 'button', class: 'lp-btn' + (primary ? ' lp-btn-primary' : ''), onclick: () => runAction(name) }, text);
    };
    const files = Array.isArray(p.files) ? p.files : [];
    const history = Array.isArray(p.history) ? p.history : [];
    const missing = Array.isArray(p.missingReasons) ? p.missingReasons : [];
    return h('article', { class: 'lp-detail', 'aria-label': '论文详情' },
      h('div', { class: 'lp-detail-head' },
        h('div', null,
          h('h2', null, p.title || '未命名论文'),
          h('p', { class: 'lp-meta' }, [p.number || '归档编号待确认', p.version ? '版本 ' + p.version : '', p.revision ? '修订 ' + p.revision : ''].filter(Boolean).join(' · ')),
          h('p', { class: 'lp-meta' }, '提交人：' + (p.owner && (p.owner.name || p.owner.login) || '待确认') + ' · 审核人：' + (advisor.name || advisor.login || '待确认'))
        ),
        statusLine(p)
      ),
      p.returnReason ? h('div', { class: 'lp-banner lp-banner-warn', role: 'alert' }, '退回原因：' + p.returnReason + (p.returnedBy ? '（' + p.returnedBy + '）' : '')) : null,
      missing.length ? h('div', { class: 'lp-banner lp-banner-warn' }, '材料说明：' + missing.join('；')) : null,
      editable(p) ? h('section', { class: 'lp-section' }, h('h3', null, '编辑草稿'), editForm(p)) : null,
      h('dl', { class: 'lp-meta-grid' },
        h('div', null, h('dt', null, '作者'), h('dd', null, p.authors || '—')),
        h('div', null, h('dt', null, '发表'), h('dd', null, (PUBLICATION[p.publicationStatus] || p.publicationStatus || '—') + (p.publishedAt ? ' · ' + p.publishedAt : ''))),
        h('div', null, h('dt', null, '刊物/会议'), h('dd', null, p.venue || '—')),
        h('div', null, h('dt', null, 'DOI'), h('dd', null, p.doi || '—')),
        h('div', null, h('dt', null, '项目编号'), h('dd', null, p.project || '—')),
        h('div', null, h('dt', null, '备注'), h('dd', null, p.notes || '—')),
        h('div', null, h('dt', null, '备份状态'), h('dd', null, label(p.backupStatus, BACKUP))))
      ,
      h('div', { class: 'lp-actions' }, actionButton('save', '保存草稿'), actionButton('submit', '提交审核', true), actionButton('revise', '修订后重新提交'), actionButton('return', '退回'), actionButton('approve', '确认归档', true), actionButton('reassign', '改派导师'), state.capabilities.export ? h('a', { class: 'lp-btn', href: apiBase + '/export?paperId=' + encodeURIComponent(p.id), target: '_blank', rel: 'noopener' }, '单篇资料包') : null),
      h('section', { class: 'lp-section' },
        h('h3', null, '论文材料'),
        h('div', { class: 'lp-drop', ondragover: (e) => e.preventDefault(), ondrop: (e) => { e.preventDefault(); handleDrop(e.dataTransfer); } },
          h('p', null, '拖入文件或目录；也可以从个人文件或公共库选择。请选择上传位置，避免直接放到论文根目录。空项目请在下方的说明中写明。'),
          h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '上传到'),
            h('select', { onchange: (e) => { state.uploadTarget = e.target.value; } }, TEMPLATE_FOLDERS.map((f) => { const o = h('option', { value: f }, f); o.selected = state.uploadTarget === f; return o; }))
          ),
          h('div', { class: 'lp-upload-buttons' },
            h('label', { class: 'lp-btn' }, '添加文件', h('input', { type: 'file', multiple: true, class: 'lp-sr-only', onchange: (e) => handleInput(e.target, false) })),
            h('label', { class: 'lp-btn' }, '添加目录', h('input', { type: 'file', multiple: true, webkitdirectory: true, directory: true, class: 'lp-sr-only', onchange: (e) => handleInput(e.target, true) })),
            h('button', { type: 'button', class: 'lp-btn', onclick: openImport }, '从个人文件/公共库选择'),
            h('button', { type: 'button', class: 'lp-btn', onclick: createDirectory }, '新建目录')
          )
        ),
        state.uploads.length ? h('ul', { class: 'lp-uploads' }, state.uploads.map((u) => h('li', null, h('span', null, u.path + ' · ' + u.status), u.retry ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: u.retry }, '重试') : null))) : null,
        files.length ? h('ul', { class: 'lp-files' }, files.map((f) => h('li', null,
          h('span', { class: 'lp-file-path' }, (f.isDir ? '📁 ' : '📄 ') + (f.path || f.name || '') + (f.isDir ? '' : ' · ' + fileSize(f.size))),
          f.isDir ? null : h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => openFile(p, f) }, '预览'),
          h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => renameFile(p, f) }, '重命名'),
          h('button', { type: 'button', class: 'lp-btn lp-btn-small lp-btn-danger', onclick: () => deleteFile(p, f) }, '删除')
        ))) : h('p', { class: 'lp-empty' }, '还没有材料。至少添加一份论文材料；缺少科研数据或代码时请说明原因。')
      ),
      h('section', { class: 'lp-section' },
        h('h3', null, '审核与版本历史'),
        history.length ? h('ol', { class: 'lp-history' }, history.map((item) => h('li', null, [item.at, item.actor, item.action, item.detail].filter(Boolean).join(' · ')))) : h('p', { class: 'lp-empty' }, '暂无历史记录。'),
        (p.versionDiff || p.diff) ? h('div', { class: 'lp-diff' }, h('h4', null, '版本差异'), h('pre', null, typeof (p.versionDiff || p.diff) === 'string' ? (p.versionDiff || p.diff) : JSON.stringify(p.versionDiff || p.diff, null, 2))) : null
      )
    );
  }

  function fileSize(size) {
    const n = Number(size || 0);
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KiB';
    return (n / 1024 / 1024).toFixed(1) + ' MiB';
  }

  function stopExportPolling() {
    if (state.exportTimer) { clearTimeout(state.exportTimer); state.exportTimer = null; }
  }

  function safeDownloadUrl(url) {
    if (!url) return '';
    try {
      const parsed = new URL(url, window.location.origin);
      if (parsed.origin !== window.location.origin) return '';
      if (!parsed.pathname.startsWith('/')) return '';
      return url;
    } catch { return ''; }
  }

  function exportStatusNode() {
    const job = state.exportJob; if (!job) return null;
    const url = safeDownloadUrl(job.downloadUrl);
    return h('div', { class: 'lp-banner lp-banner-' + (job.state === 'failed' ? 'error' : 'info'), role: 'status' },
      '导出状态：' + job.state + ' · 共 ' + (job.count ?? '未知') + ' 项 · 已处理 ' + (job.processed ?? 0),
      job.message ? ' · ' + job.message : '',
      url && job.state === 'done' ? h('a', { class: 'lp-btn lp-btn-small', href: url, target: '_blank', rel: 'noopener' }, '下载导出文件') : null
    );
  }

  async function pollExport(id) {
    try {
      const job = await api('/exports/' + encodeURIComponent(id));
      state.exportJob = { id, state: job.state || job.status || 'running', count: job.count, processed: job.processed, downloadUrl: job.downloadUrl || '', message: job.message || '' };
      render();
      if (['done', 'failed'].includes(state.exportJob.state)) { stopExportPolling(); return; }
      state.exportTimer = setTimeout(() => { void pollExport(id); }, 2000);
    } catch (e) {
      stopExportPolling(); state.exportJob = { ...(state.exportJob || {}), id, state: 'failed', message: e.message }; render();
    }
  }

  async function startExport(type) {
    stopExportPolling();
    if (type === 'bundle' && !state.selected.length) { setError('请先勾选要导出的论文'); return; }
    const items = state.selected.map((id) => { const p = state.papers.find((x) => x.id === id); return { paperId: id, version: p && p.version ? p.version : 1 }; });
    const body = {
      type, scope: state.scope, search: state.search, year: state.year ? Number(state.year) : null,
      publicationStatus: state.publication || null, workflow: state.workflow || null, status: state.workflow || null, title: state.search || null,
      items: type === 'bundle' ? items : [],
    };
    try {
      const created = await api('/exports', { method: 'POST', body });
      const id = created.id || created.exportId;
      if (!id) throw new Error('导出任务缺少编号');
      state.exportJob = { id, state: created.state || created.status || 'queued', count: created.count, processed: created.processed || 0, downloadUrl: created.downloadUrl || '', message: created.message || '' };
      render();
      if (['done', 'failed'].includes(state.exportJob.state)) return;
      state.exportTimer = setTimeout(() => { void pollExport(id); }, 1000);
    } catch (e) { setError(e.message); }
  }

  function render() {
    if (!root) return;
    const header = renderHeader();
    const tabs = scopeTabs();
    let content;
    if (state.scope === 'people') {
      content = h('section', { class: 'lp-section' }, h('h2', null, '师生管理'), peopleNode());
    } else if (state.loading && !state.papers.length) {
      content = h('div', { class: 'lp-empty' }, '正在读取论文…');
    } else {
      content = h('div', { class: 'lp-columns' },
        h('section', { class: 'lp-list-pane', 'aria-label': '论文列表' }, filters(), listNode()),
        h('section', { class: 'lp-detail-pane' }, detailNode())
      );
    }
    const nodes = [header, tabs, content];
    if (state.exportJob) nodes.push(exportStatusNode());
    root.replaceChildren(...nodes);
  }

  function renderList() { render(); }

  async function loadMe() {
    const me = await api('/me');
    state.profile = me.profile || {};
    state.advisors = me.advisors || [];
    state.capabilities = me.capabilities || {};
  }

  async function loadList() {
    state.loading = true; state.error = '';
    render();
    try {
      const all = []; let cursor = ''; let pages = 0;
      do {
        const params = ['scope=' + encodeURIComponent(state.scope), 'limit=100'];
        if (cursor) params.push('cursor=' + encodeURIComponent(cursor));
        const data = await api('/papers?' + params.join('&'));
        const items = Array.isArray(data.items) ? data.items : Array.isArray(data) ? data : [];
        all.push(...items); cursor = data.nextCursor || ''; pages += 1;
      } while (cursor && pages < 50);
      state.papers = all;
      state.total = all.length;
    } catch (e) { state.error = e.message; state.papers = []; }
    finally { state.loading = false; render(); }
  }

  async function refresh() {
    if (state.scope === 'people') { await loadPeople(); return; }
    await loadList();
    if (state.detail) await selectPaper(state.detail.id, true);
  }

  async function selectPaper(id, silent) {
    try {
      state.detail = await api('/papers/' + encodeURIComponent(id));
      state.error = '';
    } catch (e) { state.error = e.message; }
    if (!silent) render();
    else render();
  }

  function switchScope(scope) {
    state.scope = scope; state.detail = null;
    if (scope === 'people') { loadPeople(); } else { loadList(); }
  }

  function openCreate() {
    const statusOptions = Object.entries(PUBLICATION);
    const form = h('form', { class: 'lp-form', onsubmit: (e) => { e.preventDefault(); submitCreate(new FormData(e.target)); } },
      h('label', null, '标题 *', h('input', { name: 'title', required: true })),
      h('label', null, '全部作者 *（逗号或换行分隔）', h('input', { name: 'authors', required: true, value: state.profile && state.profile.name || '' })),
      h('label', null, '发表年份', h('input', { name: 'year', type: 'number', min: '1900', max: String(new Date().getFullYear()), value: String(new Date().getFullYear()) })),
      h('label', null, '审核导师 *', h('select', { name: 'advisorUid', required: true }, state.advisors.map((a) => h('option', { value: a.uid }, (a.name || '姓名待补') + '（' + (a.login || a.uid) + '）')))),
      h('label', null, '发表状态 *', h('select', { name: 'publicationStatus' }, statusOptions.map(([v, t]) => h('option', { value: v }, t)))),
      h('label', null, '发表日期（已发表必填）', h('input', { name: 'publishedAt', type: 'date' })),
      h('label', null, '刊物/会议', h('input', { name: 'venue' })),
      h('label', null, 'DOI', h('input', { name: 'doi' })),
      h('label', null, '项目编号', h('input', { name: 'project' })),
      h('label', null, '缺项说明（每行一项；如数据、代码不适用请写明）', h('textarea', { name: 'missingReasons', rows: '2', placeholder: '数据：理论研究无数据\n代码：仅理论证明' })),
      h('label', null, '备注（独立字段）', h('textarea', { name: 'notes', rows: '3' })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '保存草稿'))
    );
    openDialog('新建论文', form);
  }

  async function submitCreate(data) {
    const body = metadataFromFormData(data);
    try {
      const created = await api('/papers', { method: 'POST', body });
      if (body.missingReasons && body.missingReasons.length) {
        await api('/papers/' + created.id + '/save', { method: 'POST', body: { revision: created.revision, ...body } });
      }
      closeDialog();
      state.scope = 'mine';
      await loadList();
    } catch (e) { setError(e.message); }
  }

  function metadataFromFormData(data) {
    const authors = String(data.get('authors') || '').split(/[,，\n]+/).map((x) => x.trim()).filter(Boolean);
    const year = Number(data.get('year') || new Date().getFullYear());
    return {
      title: String(data.get('title') || '').trim(), authors, advisorUid: String(data.get('advisorUid') || ''),
      missingReasons: String(data.get('missingReasons') || '').split(/\n+/).map((x) => x.trim()).filter(Boolean),
      publicationStatus: String(data.get('publicationStatus') || 'planned'), year,
      publishedAt: String(data.get('publishedAt') || '') || null, venue: String(data.get('venue') || ''),
      doi: String(data.get('doi') || ''), project: String(data.get('project') || ''), notes: String(data.get('notes') || ''),
    };
  }

  function openDialog(title, content) {
    let dialog = document.getElementById('lab-papers-dialog');
    if (dialog) dialog.remove();
    dialog = h('dialog', { id: 'lab-papers-dialog', class: 'lp-dialog' },
      h('h2', null, title), content,
      h('button', { type: 'button', class: 'lp-dialog-close', 'aria-label': '关闭', onclick: closeDialog }, '×')
    );
    document.body.append(dialog);
    if (typeof dialog.showModal === 'function') dialog.showModal(); else dialog.setAttribute('open', '');
  }

  function closeDialog() { const d = document.getElementById('lab-papers-dialog'); if (d) d.remove(); }

  function reasonDialog(title, labelText, onSubmit) {
    const form = h('form', { class: 'lp-form', onsubmit: (e) => { e.preventDefault(); const reason = new FormData(e.target).get('reason'); if (!String(reason).trim()) return; onSubmit(String(reason).trim()); } },
      h('label', null, labelText + ' *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认'))
    );
    openDialog(title, form);
  }

  async function runAction(name) {
    const p = state.detail;
    if (!p) return;
    if (name === 'reassign') {
      if (state.capabilities.directory && !state.people.length) await loadPeople();
      await reassignDialog(p);
      return;
    }
    if (name === 'return' || name === 'revise') {
      reasonDialog(name === 'return' ? '退回论文' : '修订说明', name === 'return' ? '退回原因' : '修订内容', async (reason) => {
        try { await api('/papers/' + p.id + '/' + name, { method: 'POST', body: { revision: p.revision, reason } }); closeDialog(); await refresh(); }
        catch (e) { closeDialog(); setError(e.message); }
      });
      return;
    }
    try {
      if (name === 'save' || name === 'submit') {
        const form = document.getElementById('lp-edit-form');
        let revision = p.revision;
        if (form) {
          const payload = metadataFromFormData(new FormData(form));
          if (!payload.title) throw new Error('标题必填');
          if (!payload.authors.length) throw new Error('至少填写一位作者');
          if (!payload.advisorUid) throw new Error('请选择导师');
          const saved = await api('/papers/' + p.id + '/save', { method: 'POST', body: { revision, ...payload } });
          revision = Number(saved && saved.revision !== undefined ? saved.revision : revision + 1);
          if (name === 'save') { await refresh(); return; }
        } else if (name === 'save') {
          throw new Error('当前没有可编辑的草稿表单');
        }
        try { await api('/papers/' + p.id + '/submit', { method: 'POST', body: { revision } }); await refresh(); }
        catch (submitError) { await refresh(); setError(submitError.message); }
        return;
      }
      await api('/papers/' + p.id + '/' + name, { method: 'POST', body: { revision: p.revision } });
      await refresh();
    } catch (e) { setError(e.message); }
  }

  async function reassignDialog(p) {
    let options = Array.isArray(p.advisors) ? p.advisors : [];
    if (!options.length) { const row = (state.people || []).find((x) => x.uid === (p.owner && p.owner.uid)); if (row && Array.isArray(row.advisors)) options = row.advisors; }
    if (!options.length && p.advisor && p.advisor.uid) options = [p.advisor];
    if (!options.length) { setError('该学生当前没有已绑定导师，无法改派'); return; }
    const form = h('form', { class: 'lp-form', onsubmit: async (e) => {
      e.preventDefault(); const d = new FormData(e.target); const advisorUid = String(d.get('advisorUid') || ''); const reason = String(d.get('reason') || '').trim();
      if (!advisorUid || !reason) return;
      try { await api('/papers/' + p.id + '/reassign', { method: 'POST', body: { revision: p.revision, advisorUid, reason } }); closeDialog(); await refresh(); }
      catch (err) { closeDialog(); setError(err.message); }
    } },
      h('label', null, '当前绑定导师（仅可改派给该学生已绑定导师）*', h('select', { name: 'advisorUid', required: true }, options.map((a) => h('option', { value: a.uid }, (a.name || '姓名待补') + '（' + (a.login || a.uid) + '）')))),
      h('label', null, '改派原因 *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认改派'))
    );
    openDialog('改派导师', form);
  }

  function openFile(p, f) {
    const url = apiBase + '/papers/' + encodeURIComponent(p.id) + '/download?fileId=' + encodeURIComponent(f.fileId || '');
    window.open(url, '_blank', 'noopener');
  }

  async function createDirectory() {
    const p = state.detail; if (!p) return;
    const path = window.prompt('新目录名称（可包含父目录）'); if (!path) return;
    try { await api('/papers/' + p.id + '/files/mkdir', { method: 'POST', body: { path } }); await refresh(); } catch (e) { setError(e.message); }
  }

  async function renameFile(p, f) {
    const path = window.prompt('新路径', f.path || ''); if (!path || path === f.path) return;
    try { await api('/papers/' + p.id + '/files/rename', { method: 'POST', body: { fileId: f.fileId, path } }); await refresh(); } catch (e) { setError(e.message); }
  }

  async function deleteFile(p, f) {
    if (!window.confirm('删除文件：' + (f.path || ''))) return;
    try { await api('/papers/' + p.id + '/files/delete', { method: 'POST', body: { fileId: f.fileId } }); await refresh(); } catch (e) { setError(e.message); }
  }

  function davUrl(path) {
    const uid = state.profile && state.profile.uid;
    const clean = String(path || '').replace(/^\/+|\/+$/g, '');
    return window.location.origin + '/remote.php/dav/files/' + encodeURIComponent(uid || '') + '/' + clean.split('/').filter(Boolean).map(encodeURIComponent).join('/');
  }

  function davRoot(source) {
    if (source === 'datasets') return 'datasets';
    if (source === 'models') return 'models';
    return 'Documents';
  }

  function importTarget(entry) {
    const root = davRoot(state.davSource);
    let rel = entry.path;
    if (rel === root) rel = '';
    else if (rel.startsWith(root + '/')) rel = rel.slice(root.length + 1);
    return state.uploadTarget + (rel ? '/' + rel : '/' + (entry.name || 'imported'));
  }

  function davParse(xml, path) {
    const out = [];
    const responses = Array.from(xml.getElementsByTagNameNS('DAV:', 'response'));
    for (const response of responses) {
      const hrefNode = response.getElementsByTagNameNS('DAV:', 'href')[0];
      if (!hrefNode) continue;
      let decoded = '';
      try { decoded = decodeURIComponent(hrefNode.textContent || ''); } catch { decoded = hrefNode.textContent || ''; }
      const name = decoded.split('/').filter(Boolean).pop() || '';
      if (!name) continue;
      const isDir = response.getElementsByTagNameNS('DAV:', 'collection').length > 0;
      const childPath = path ? path + '/' + name : name;
      if (childPath === path || decoded.replace(/\/+$/, '') === '/' + path.replace(/^\/+/, '')) continue;
      let fileId = '';
      try { fileId = (response.getElementsByTagNameNS('http://owncloud.org/ns', 'fileid')[0] || {}).textContent || ''; } catch {}
      if (!fileId) { const n = response.getElementsByTagName('oc:fileid')[0]; if (n) fileId = n.textContent || ''; }
      const sizeNode = response.getElementsByTagNameNS('DAV:', 'getcontentlength')[0];
      out.push({ name, path: childPath, isDir, fileId: String(fileId || '').trim(), size: sizeNode ? Number(sizeNode.textContent || 0) : 0 });
    }
    return out.sort((a, b) => (a.isDir === b.isDir ? a.name.localeCompare(b.name) : (a.isDir ? -1 : 1)));
  }

  async function davList(path) {
    const body = '<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><d:resourcetype/><d:getcontentlength/><oc:fileid/></d:prop></d:propfind>';
    const res = await fetch(davUrl(path), { method: 'PROPFIND', credentials: 'same-origin', headers: { Depth: '1', 'Content-Type': 'application/xml', ...(requestToken ? { requesttoken: requestToken } : {}) }, body });
    if (!res.ok) throw new Error('无法读取目录（' + res.status + '），请确认已登录且有权限');
    const xml = new DOMParser().parseFromString(await res.text(), 'application/xml');
    return davParse(xml, path);
  }

  function renderImportList() {
    const host = document.getElementById('lp-dav-list'); if (!host) return;
    const fail = document.getElementById('lp-dav-failures');
    host.replaceChildren();
    if (!state.davEntries.length) host.append(h('p', { class: 'lp-empty' }, '此目录没有可读取文件。'));
    else host.append(h('ul', { class: 'lp-dav-list' }, state.davEntries.map((entry) => h('li', null,
      h('span', { class: 'lp-file-path' }, (entry.isDir ? '📁 ' : '📄 ') + entry.name + (entry.isDir ? '' : ' · ' + fileSize(entry.size))),
      entry.isDir ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => { state.davPath = entry.path; void browseDav(); } }, '进入') : null,
      entry.isDir ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => { void importDavDirectory(entry.path); } }, '递归导入目录') : null,
      !entry.isDir ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => { void importDavFile(entry); } }, '导入') : null
    ))));
    if (fail) fail.textContent = state.davFailures.length ? '失败项：' + state.davFailures.join('；') : '';
  }

  async function browseDav() {
    state.davFailures = [];
    const host = document.getElementById('lp-dav-list'); if (host) host.textContent = '正在读取…';
    try { state.davEntries = await davList(state.davPath); state.error = ''; }
    catch (e) { state.davEntries = []; state.error = e.message; state.davFailures = [e.message]; }
    const label = document.getElementById('lp-dav-path-label'); if (label) label.textContent = '/files/' + (state.profile && state.profile.uid || '') + '/' + state.davPath;
    renderImportList();
  }

  async function importNode(nodeId, targetPath) {
    const p = state.detail; if (!p) return;
    const n = Number(nodeId);
    if (!Number.isInteger(n) || n <= 0) throw new Error('文件没有有效的 oc:fileid');
    await api('/papers/' + p.id + '/files/import', { method: 'POST', body: { nodeId: n, path: targetPath } });
  }

  async function importDavFile(entry) {
    try {
      await importNode(entry.fileId, importTarget(entry));
      await refresh();
      state.davFailures = state.davFailures.filter((x) => !x.includes(entry.name));
      renderImportList();
    } catch (e) {
      state.davFailures.push(entry.name + '：' + e.message); renderImportList();
    }
  }

  async function importDavDirectory(path) {
    async function walk(dir, selected) {
      const entries = await davList(dir);
      for (const entry of entries) {
        if (entry.isDir) await walk(entry.path, selected);
        else selected.push(entry);
      }
    }
    const selected = [];
    try { await walk(path, selected); } catch (e) { state.davFailures.push(path + '：' + e.message); renderImportList(); return; }
    for (const entry of selected) {
      try { await importNode(entry.fileId, importTarget(entry)); }
      catch (e) { state.davFailures.push(entry.name + '：' + e.message); renderImportList(); }
    }
    await refresh(); renderImportList();
  }

  async function openImport() {
    const p = state.detail; if (!p) return;
    state.davSource = 'personal'; state.davPath = davRoot('personal'); state.davEntries = []; state.davFailures = [];
    const content = h('div', { class: 'lp-import' },
      h('div', { class: 'lp-filters' },
        h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '来源'),
          h('select', { onchange: (e) => { state.davSource = e.target.value; state.davPath = davRoot(state.davSource); void browseDav(); } },
            h('option', { value: 'personal' }, '个人文件（Documents）'),
            h('option', { value: 'datasets' }, '公共数据集（只读）'),
            h('option', { value: 'models' }, '公共模型（只读）')))
        ),
        h('div', { class: 'lp-filters' },
          h('span', { id: 'lp-dav-path-label', class: 'lp-meta' }, '正在读取…'),
          h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => { void browseDav(); } }, '刷新'),
          h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => { state.davPath = davRoot(state.davSource); void browseDav(); } }, '返回根')
        ),
        h('p', { class: 'lp-meta' }, '只枚举你当前选择且有权限的目录；每个文件使用 Nextcloud oc:fileid 导入，不要求手填节点编号。目标路径固定在上传目录下的相对层次。'),
        h('div', { id: 'lp-dav-list', class: 'lp-dav-list' }, '正在读取…'),
        h('div', { id: 'lp-dav-failures', class: 'lp-banner lp-banner-warn', role: 'status' })
      );
    openDialog('从个人文件或公共库选择', content);
    await browseDav();
  }

  function handleInput(input, directory) {
    const files = Array.from(input.files || []);
    const entries = files.map((file) => ({ file, path: (directory && file.webkitRelativePath) ? file.webkitRelativePath : file.name }));
    uploadEntries(entries);
    input.value = '';
  }

  async function handleDrop(dataTransfer) {
    const items = dataTransfer && dataTransfer.items ? Array.from(dataTransfer.items) : [];
    const entries = [];
    const readEntry = (entry, prefix) => new Promise((resolve) => {
      if (entry.isFile) { entry.file((file) => { entries.push({ file, path: prefix + file.name }); resolve(); }); return; }
      const reader = entry.createReader();
      const readBatch = () => reader.readEntries(async (batch) => {
        if (!batch.length) { resolve(); return; }
        for (const child of batch) await readEntry(child, prefix + entry.name + '/');
        readBatch();
      });
      readBatch();
    });
    for (const item of items) {
      const entry = item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
      if (entry) await readEntry(entry, '');
      else if (item.kind === 'file') { const file = item.getAsFile(); if (file) entries.push({ file, path: file.name }); }
    }
    if (!entries.length && dataTransfer && dataTransfer.files) {
      Array.from(dataTransfer.files).forEach((file) => entries.push({ file, path: file.name }));
    }
    uploadEntries(entries);
  }

  const SHA_K = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
  class StreamingSha256 {
    constructor() { this.h = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]); this.buf = new Uint8Array(64); this.bufLen = 0; this.total = 0; }
    update(bytes) {
      this.total += bytes.length;
      let offset = 0;
      if (this.bufLen) { const take = Math.min(64 - this.bufLen, bytes.length); this.buf.set(bytes.subarray(0, take), this.bufLen); this.bufLen += take; offset = take; if (this.bufLen === 64) { this.block(this.buf, 0); this.bufLen = 0; } }
      while (offset + 64 <= bytes.length) { this.block(bytes, offset); offset += 64; }
      if (offset < bytes.length) { this.buf.set(bytes.subarray(offset), 0); this.bufLen = bytes.length - offset; }
    }
    block(bytes, off) {
      const w = new Uint32Array(64);
      for (let i = 0; i < 16; i++) w[i] = ((bytes[off+i*4]<<24)|(bytes[off+i*4+1]<<16)|(bytes[off+i*4+2]<<8)|bytes[off+i*4+3]) >>> 0;
      for (let i = 16; i < 64; i++) { const s0 = ((w[i-15]>>>7)|(w[i-15]<<25)) ^ ((w[i-15]>>>18)|(w[i-15]<<14)) ^ (w[i-15]>>>3); const s1 = ((w[i-2]>>>17)|(w[i-2]<<15)) ^ ((w[i-2]>>>19)|(w[i-2]<<13)) ^ (w[i-2]>>>10); w[i] = (w[i-16] + s0 + w[i-7] + s1) >>> 0; }
      let [a,b,c,d,e,f,g,hh] = this.h;
      for (let i = 0; i < 64; i++) { const S1 = ((e>>>6)|(e<<26)) ^ ((e>>>11)|(e<<21)) ^ ((e>>>25)|(e<<7)); const ch = (e & f) ^ (~e & g); const t1 = (hh + S1 + ch + SHA_K[i] + w[i]) >>> 0; const S0 = ((a>>>2)|(a<<30)) ^ ((a>>>13)|(a<<19)) ^ ((a>>>22)|(a<<10)); const maj = (a & b) ^ (a & c) ^ (b & c); const t2 = (S0 + maj) >>> 0; hh = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0; }
      this.h[0] = (this.h[0] + a) >>> 0; this.h[1] = (this.h[1] + b) >>> 0; this.h[2] = (this.h[2] + c) >>> 0; this.h[3] = (this.h[3] + d) >>> 0; this.h[4] = (this.h[4] + e) >>> 0; this.h[5] = (this.h[5] + f) >>> 0; this.h[6] = (this.h[6] + g) >>> 0; this.h[7] = (this.h[7] + hh) >>> 0;
    }
    digest() {
      const bits = this.total * 8;
      const pad = new Uint8Array(((this.bufLen + 9 + 63) >> 6) * 64);
      pad.set(this.buf.subarray(0, this.bufLen)); pad[this.bufLen] = 0x80;
      const view = new DataView(pad.buffer); view.setUint32(pad.length - 8, Math.floor(bits / 0x100000000)); view.setUint32(pad.length - 4, bits >>> 0);
      for (let off = 0; off < pad.length; off += 64) this.block(pad, off);
      return Array.from(this.h).map((v) => v.toString(16).padStart(8, '0')).join('');
    }
  }
  async function sha256Hex(file) {
    const hasher = new StreamingSha256();
    const chunk = 1024 * 1024;
    for (let offset = 0; offset < file.size; offset += chunk) {
      const data = await file.slice(offset, Math.min(offset + chunk, file.size)).arrayBuffer();
      hasher.update(new Uint8Array(data));
    }
    return hasher.digest();
  }

  async function uploadEntries(entries) {
    const p = state.detail; if (!p || !entries.length) return;
    for (const entry of entries) {
      const targetPath = state.uploadTarget && !entry.path.startsWith(state.uploadTarget + '/') ? state.uploadTarget + '/' + entry.path : entry.path;
      const item = { path: targetPath, status: '等待上传', retry: null };
      state.uploads.push(item); render();
      const run = async () => {
        item.retry = null; item.status = '正在上传'; render();
        try {
          const sha = await sha256Hex(entry.file);
          let init = await api('/papers/' + p.id + '/files/init', { method: 'POST', body: { path: targetPath, size: entry.file.size, sha256: sha } });
          const chunkSize = Number(init.chunkSize || 1024 * 1024);
          let offset = Number(init.offset || 0);
          while (offset < entry.file.size) {
            const end = Math.min(offset + chunkSize, entry.file.size);
            const blob = entry.file.slice(offset, end);
            let response = await api('/papers/' + p.id + '/files/chunk?uploadId=' + encodeURIComponent(init.uploadId) + '&offset=' + offset, { method: 'POST', body: blob });
            offset = Number(response && response.offset !== undefined ? response.offset : end);
            item.status = '已上传 ' + Math.round(offset / entry.file.size * 100) + '%'; render();
          }
          await api('/papers/' + p.id + '/files/complete', { method: 'POST', body: { uploadId: init.uploadId, path: targetPath, size: entry.file.size, sha256: sha } });
          item.status = '上传完成'; item.retry = null;
        } catch (e) {
          item.status = '上传失败：' + e.message; item.retry = run;
        }
        render();
      };
      await run();
    }
    await refresh();
  }

  async function loadPeople(append) {
    state.loading = true; render();
    try {
      const params = ['limit=50'];
      if (state.directoryQuery) params.push('query=' + encodeURIComponent(state.directoryQuery));
      if (append && state.peopleNext) params.push('cursor=' + encodeURIComponent(state.peopleNext));
      const data = await api('/directory?' + params.join('&'));
      const items = Array.isArray(data.items) ? data.items : Array.isArray(data) ? data : [];
      state.people = append ? state.people.concat(items) : items;
      state.peopleTotal = Number(data.total || state.people.length);
      state.peopleNext = data.nextCursor || null;
      state.error = '';
    } catch (e) { state.error = e.message; state.people = []; state.peopleNext = null; }
    finally { state.loading = false; render(); }
  }

  function peopleNode() {
    const search = h('div', { class: 'lp-filters' },
      h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '搜索姓名或登录名'),
        h('input', { type: 'search', value: state.directoryQuery, onkeydown: (e) => { if (e.key === 'Enter') { state.directoryQuery = e.target.value; loadPeople(); } }, onchange: (e) => { state.directoryQuery = e.target.value; loadPeople(); } })
      ),
      h('button', { type: 'button', class: 'lp-btn', onclick: () => loadPeople() }, '筛选'),
      h('span', { class: 'lp-count' }, '共 ' + (state.peopleTotal || state.people.length) + ' 个账号')
    );
    if (!state.people.length) return h('div', null, search, h('p', { class: 'lp-empty' }, '没有符合条件的账号。'));
    const rows = state.people.map((row) => h('tr', null,
      h('td', null, row.name || row.uid || '姓名待补'),
      h('td', null, row.login || row.uid || '—'),
      h('td', null, (row.advisors || []).map((a) => a.name || a.login || a.uid).join('、') || '未指定'),
      h('td', null, h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => reassignPerson(row) }, '改派'))
    ));
    const thead = h('thead', null, h('tr', null,
      h('th', null, '学生'), h('th', null, '登录'), h('th', null, '导师'), h('th', null, '操作')
    ));
    return h('div', null, search,
      h('table', { class: 'lp-table' }, thead, h('tbody', null, rows)),
      state.peopleNext ? h('button', { type: 'button', class: 'lp-btn', onclick: () => loadPeople(true) }, '加载更多') : null
    );
  }

  function reassignPerson(row) {
    const options = advisorChoices((row.advisors && row.advisors[0] && row.advisors[0].uid) || '');
    const selected = new Set((row.advisors || []).map((a) => a.uid));
    const form = h('form', { class: 'lp-form', onsubmit: async (e) => {
      e.preventDefault(); const d = new FormData(e.target); const select = e.target.querySelector('select[name=advisorUids]');
      const advisorUids = Array.from(select.selectedOptions).map((o) => o.value); const reason = String(d.get('reason') || '').trim();
      if (!advisorUids.length) { setError('至少保留一位导师'); return; }
      if (!reason) return;
      try { await api('/assign', { method: 'POST', body: { studentUid: row.uid, advisorUids, reason } }); closeDialog(); await loadPeople(); }
      catch (err) { closeDialog(); setError(err.message); }
    } },
      h('label', null, '导师集合（保留已绑定；可多选；不会静默覆盖） *', h('select', { name: 'advisorUids', multiple: true, size: '5', required: true }, options.map((a) => { const o = h('option', { value: a.uid }, (a.name || '姓名待补') + '（' + (a.login || a.uid) + '）'); o.selected = selected.has(a.uid); return o; }))),
      h('label', null, '变更原因 *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '保存导师关系'))
    );
    openDialog('编辑导师关系', form);
  }

  window.addEventListener('beforeunload', stopExportPolling);

  async function boot() {
    render();
    try {
      await loadMe();
      await loadList();
    } catch (e) {
      state.error = e.message; state.loading = false; render();
    }
  }

  boot();
})();
