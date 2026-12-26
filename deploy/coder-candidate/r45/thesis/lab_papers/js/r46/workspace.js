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
    filtersOpen: false,
    search: '',
    year: '',
    publication: '',
    workflow: '',
    loading: true,
    error: '',
    people: [],
    peopleNext: null,
    peopleTotal: 0,
    directoryQuery: '',
    exportJob: null,
    exportTimer: null,
    selected: [],
    davSource: 'personal',
    davPath: 'Documents',
    davEntries: [],
    davFailures: [],
    uploadQueues: {},
    drafts: {},
    restoreItem: null,
    storageWarning: false,
    wizard: null,
    wizardBusy: false,
    dialogKind: null,
    dialogReturnFocus: null,
    fileLimit: 50,
    composing: false,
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
    draft: '草稿', review: '待导师审核', returned: '已退回，待补交', queued: '审核通过，待接收', archived: '已归档', failed: '归档失败',
  };
  const ACTION_LABELS = {
    create: '创建', save: '保存', submit: '提交审核', withdraw: '撤回', return: '退回', approve: '审核通过', revise: '创建新版本', reassign: '改派导师', retry: '重试归档', archive: '归档', restore: '恢复', import: '导入', complete: '上传完成',
  };
  const TEMPLATE_FOLDERS = ['01-论文材料', '02-原始数据', '03-处理后数据', '04-实验代码', '05-模型与参数', '06-实验结果', '07-投稿与录用材料', '08-其他材料'];
  const BACKUP = {
    unverified: '独立备份未验证', unknown: '独立备份未验证', none: '尚无备份记录', pending: '备份进行中', verified: '独立备份已验证', success: '独立备份已验证', failed: '备份失败', stale: '备份记录过期',
  };

  function personText(value, fallback) {
    if (value === null || value === undefined || value === '') return fallback || '账号不可用';
    if (typeof value === 'string' || typeof value === 'number') return String(value);
    if (typeof value === 'object') return value.name || fallback || '姓名待补';
    return fallback || '账号不可用';
  }

  function personBaseOptionLabel(value, candidates) {
    const name = personText(value, '姓名待补');
    const sameName = (candidates || []).filter((c) => personText(c, '') === name).length > 1;
    if (!sameName) return name;
    const hints = [];
    if (value && value.named === false) hints.push('姓名未核实');
    if (value && value.active === false) hints.push('已停用');
    if (value && value.student && !value.teacher) hints.push('学生');
    if (value && value.admin) hints.push('管理员');
    return name + (hints.length ? '（' + hints.join('，') + '）' : '');
  }

  function personOptionLabel(value, candidates) {
    const list = candidates || [];
    const base = personBaseOptionLabel(value, list);
    const count = list.filter((c) => personBaseOptionLabel(c, list) === base).length;
    return count > 1 ? base + '（同名，无法仅凭姓名区分）' : base;
  }

  function isAmbiguousPerson(value, candidates) {
    const list = candidates || [];
    const base = personBaseOptionLabel(value, list);
    return list.filter((c) => personBaseOptionLabel(c, list) === base).length > 1;
  }

  function authorsText(authors) {
    if (Array.isArray(authors)) return authors.map((a) => personText(a, '')).filter(Boolean).join('、');
    return personText(authors, '—');
  }

  function actionText(action) {
    if (!action) return '操作';
    if (typeof action === 'object') return action.label || action.name || '操作';
    return ACTION_LABELS[action] || String(action);
  }

  function formatTime(value) {
    if (!value) return '时间未记录';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    const pad = (n) => String(n).padStart(2, '0');
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function latestReturnInfo(paper) {
    if (!paper || paper.state !== 'returned') return null;
    const history = Array.isArray(paper.history) ? paper.history : [];
    let event = null;
    for (const item of history) if (item && item.action === 'return') event = item;
    if (!event) return null;
    let reason = event.reason || '';
    if (!reason) {
      const notifications = Array.isArray(paper.notifications) ? paper.notifications : [];
      const matches = notifications.filter((n) => n && (n.type === 'returned' || n.type === 'return') && n.message && (!n.version || n.version === event.version));
      if (matches.length) reason = matches[matches.length - 1].message;
    }
    return { reason: String(reason || '导师未填写文字意见，请查看历史记录。'), actor: personText(event.actor), at: formatTime(event.at), version: event.version };
  }

  function draftFor(id) { if (!state.drafts[id]) state.drafts[id] = { fields: {}, dirty: false }; return state.drafts[id]; }
  function draftValue(p, key, fallback) { const d = state.drafts[p.id]; if (d && Object.prototype.hasOwnProperty.call(d.fields, key)) return d.fields[key]; return fallback; }
  function updateDraft(p, e) { const d = draftFor(p.id); d.fields[e.target.name] = e.target.value; d.dirty = true; }
  function hasDirtyDraft() { return Boolean(state.detail && state.drafts[state.detail.id] && state.drafts[state.detail.id].dirty); }
  function clearDraft(id) { delete state.drafts[id]; }
  function canWrite(p) { return Boolean(p && Array.isArray(p.actions) && p.actions.some((a) => (typeof a === 'string' ? a : a.name) === 'save')); }
  function queueKey(p) { return p.id + ':' + (p.version || 1); }
  function currentUploads(p) { const key = queueKey(p); if (!state.uploadQueues[key]) state.uploadQueues[key] = []; return state.uploadQueues[key]; }
  function pendingUploads(p) { return currentUploads(p).filter((item) => item.phase !== 'done' && !item.abandoned); }
  function uploadLabel(item) {
    if (item.status) return item.status;
    return ({ queued: '排队中', hashing: '计算摘要', registering: '登记上传', uploading: '上传中', verifying: '校验中', done: '上传完成', failed: '上传失败' })[item.phase] || '等待上传';
  }
  function captureFocus() {
    const active = document.activeElement;
    if (!active || !root.contains(active)) return null;
    return { id: active.id, name: active.getAttribute('name'), tag: active.tagName, start: active.selectionStart, end: active.selectionEnd };
  }
  function restoreFocus(info) {
    if (!info) return;
    let node = info.id ? document.getElementById(info.id) : null;
    if (!node && info.name) { try { node = root.querySelector('[name="' + CSS.escape(info.name) + '"]'); } catch { node = null; } }
    if (!node) return;
    node.focus();
    if ((info.tag === 'TEXTAREA' || info.tag === 'INPUT') && typeof info.start === 'number' && typeof node.setSelectionRange === 'function') {
      try { node.setSelectionRange(info.start, info.end); } catch {}
    }
  }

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

  const STORAGE_PREFIX = 'lab_papers:r46:uploads:';
  function storageKey() { return STORAGE_PREFIX + ((state.profile && state.profile.uid) || 'anonymous'); }
  function readUploadRecords() {
    try { const raw = window.localStorage.getItem(storageKey()); const parsed = raw ? JSON.parse(raw) : []; return Array.isArray(parsed) ? parsed : []; }
    catch (e) { state.storageWarning = true; return []; }
  }
  function writeUploadRecords(records) {
    try { window.localStorage.setItem(storageKey(), JSON.stringify(records)); }
    catch (e) { state.storageWarning = true; }
  }
  function persistItem(item) {
    if (!item || !state.profile || !state.profile.uid) return;
    const records = readUploadRecords().filter((r) => r.id !== item.id);
    records.push({
      id: item.id,
      paperId: item.paperId,
      version: item.version,
      targetPath: item.targetPath,
      name: item.name || item.targetPath.split('/').pop(),
      size: item.size || (item.file && item.file.size) || 0,
      sha256: item.sha256 || item.expectedSha || '',
      uploadId: item.uploadId || item.priorUploadId || '',
      offset: item.offset || 0,
      registered: Boolean(item.registered || item.priorUploadId)
    });
    writeUploadRecords(records);
  }
  function removePersisted(id) {
    writeUploadRecords(readUploadRecords().filter((r) => r.id !== id));
  }
  function recordsFor(p) {
    return readUploadRecords().filter((r) => r.paperId === p.id && Number(r.version || 1) === Number(p.version || 1));
  }
  function fileInPaper(p, item) {
    const files = Array.isArray(p && p.files) ? p.files : [];
    const target = item.targetPath || item.path;
    const size = Number(item.size || 0);
    const sha = item.sha256 || item.expectedSha || '';
    return files.some((f) => !f.isDir && f.path === target && Number(f.size) === size && (!sha || !f.sha256 || f.sha256 === sha));
  }
  function hasAnyPendingUploads() { return Object.values(state.uploadQueues).some((queue) => Array.isArray(queue) && queue.some((u) => u.phase !== 'done' && !u.abandoned)); }


  function setError(message) { state.error = message || ''; render(); }

  function statusLine(paper) {
    return h('div', { class: 'lp-statuses' },
      h('span', { class: 'lp-chip lp-chip-state', 'data-phase': paper.state }, label(paper.state, WORKFLOW))
    );
  }

  function roleGuidance() {
    const canCreate = state.profile && state.profile.student && state.capabilities.create !== false;
    if (state.scope === 'review') return ['没有待审核的论文', '学生送审后，材料会显示在这里。'];
    if (state.scope === 'all') return ['档案库暂无记录', '收到论文后，可以按年份查询。'];
    return ['还没有论文', canCreate ? '先保存草稿，备齐论文、数据和代码后再送审。' : '你提交的论文会显示在这里。'];
  }

  function renderHeader() {
    const p = state.profile || {};
    const missingName = p.student && (!p.named || (state.advisors || []).some(a => !a.name));
    const canExport = state.capabilities.export && state.scope !== 'people' && state.papers.length;
    return h('header', { class: 'lp-header' },
      h('h1', null, '论文归档'),
      h('div', { class: 'lp-header-actions' },
        canExport ? h('details', { class: 'lp-export-menu' },
          h('summary', { class: 'lp-btn' }, state.selected.length ? '导出 · 已选 ' + state.selected.length + ' 篇' : '导出'),
          h('div', null,
            [['ledger','导出台账'], ['audit','审核记录'], ['files','文件清单'], ['bundle','批量资料包']].map(([type, name]) =>
              h('button', { type: 'button', class: 'lp-btn', onclick: (e) => {
                e.currentTarget.closest('details').open = false; startExport(type);
              } }, name)),
            state.selected.length ? h('button', { type: 'button', class: 'lp-btn', onclick: () => { state.selected = []; render(); } }, '清空选择') : null)
        ) : null,
        p.student && state.capabilities.create !== false ? h('button', { type: 'button', class: 'lp-btn lp-btn-primary', onclick: openCreate }, '新建论文') : null
      ),
      missingName ? h('div', { class: 'lp-banner lp-banner-warn', role: 'status' }, '送审前请补全提交人和导师的姓名。现在可以先保存草稿。') : null,
      state.error ? h('div', { class: 'lp-banner lp-banner-error', role: 'alert' }, state.error) : null,
      state.storageWarning ? h('div', { class: 'lp-banner lp-banner-error', role: 'alert' }, '无法保存上传进度。请先完成上传，再关闭或刷新页面。') : null
    );
  }

  function scopeTabs() {
    const p = state.profile || {};
    const tabs = p.teacher && !p.student ? [] : [{ id: 'mine', label: '我的论文' }];
    if (p.teacher || p.admin || state.capabilities.review) tabs.push({ id: 'review', label: '待我审核' });
    if (p.teacher) tabs.push({ id: 'students', label: '我的学生' });
    if (p.admin || state.capabilities.manage) tabs.push({ id: 'all', label: '档案库' });
    if (p.admin || state.capabilities.directory) tabs.push({ id: 'people', label: '师生管理' });
    return h('nav', { class: 'lp-tabs', 'aria-label': '论文范围' },
      tabs.map(tab => h('button', {
        type: 'button', class: 'lp-tab' + (state.scope === tab.id ? ' lp-tab-active' : ''),
        'aria-pressed': String(state.scope === tab.id),
        onclick: () => state.scope === tab.id ? refresh() : switchScope(tab.id)
      }, tab.label)),
      h('button', { type: 'button', class: 'lp-refresh', disabled: state.loading,
        title: '刷新当前列表', onclick: refresh }, '刷新')
    );
  }

  function resetFilters() {
    state.search = state.year = state.workflow = state.publication = '';
    state.filtersOpen = state.composing = false;
  }

  function recordCount() {
    const matches = filteredPapers().length;
    return matches === state.papers.length ? '共 ' + matches + ' 篇' : matches + ' / ' + state.papers.length + ' 篇';
  }

  function filters() {
    const years = Array.from(new Set(state.papers.map((p) => (p.publishedAt || '').slice(0, 4) || (p.year ? String(p.year) : '')).filter(Boolean))).sort().reverse();
    const states = Object.keys(WORKFLOW);
    const pubs = Object.keys(PUBLICATION);
    const yearSelect = h('select', { onchange: (e) => { state.year = e.target.value; renderListOnly(); } });
    yearSelect.append(h('option', { value: '' }, '全部年份'));
    years.forEach((y) => { const o = h('option', { value: y }, y); o.selected = state.year === y; yearSelect.append(o); });
    const stateSelect = h('select', { onchange: (e) => { state.workflow = e.target.value; renderListOnly(); } });
    stateSelect.append(h('option', { value: '' }, '全部流程'));
    states.forEach((s) => { const o = h('option', { value: s }, WORKFLOW[s]); o.selected = state.workflow === s; stateSelect.append(o); });
    const pubSelect = h('select', { onchange: (e) => { state.publication = e.target.value; renderListOnly(); } });
    pubSelect.append(h('option', { value: '' }, '全部发表状态'));
    pubs.forEach((s) => { const o = h('option', { value: s }, PUBLICATION[s]); o.selected = state.publication === s; pubSelect.append(o); });
    const active = () => [state.workflow, state.publication, state.year].filter(Boolean).length;
    return h('div', { class: 'lp-library-tools' },
      h('div', { class: 'lp-search-row' },
        h('input', { id: 'lp-search', type: 'search', placeholder: '搜索标题或作者', value: state.search,
          'aria-label': '搜索标题或作者',
          oncompositionstart: () => { state.composing = true; },
          oncompositionend: e => { state.composing = false; state.search = e.target.value; renderListOnly(); },
          oninput: e => { if (state.composing) return; state.search = e.target.value; renderListOnly(); } }),
        h('button', { id: 'lp-filter-button', type: 'button', class: 'lp-btn', 'aria-controls': 'lp-filter-fields',
          'aria-expanded': String(state.filtersOpen), onclick: () => {
            state.filtersOpen = !state.filtersOpen;
            document.getElementById('lp-filter-button').setAttribute('aria-expanded', String(state.filtersOpen));
            document.getElementById('lp-filter-fields').hidden = !state.filtersOpen;
          } }, '筛选', h('span', { id: 'lp-filter-count' }, active() ? ' ' + active() : '')),
        h('span', { id: 'lp-paper-count', class: 'lp-count', 'aria-live': 'polite' }, recordCount())
      ),
      h('div', { class: 'lp-filters', id: 'lp-filter-fields', hidden: !state.filtersOpen },
        h('label', { class: 'lp-field' }, h('span', null, '年份'), yearSelect),
        h('label', { class: 'lp-field' }, h('span', null, '流程'), stateSelect),
        h('label', { class: 'lp-field' }, h('span', null, '发表'), pubSelect),
        h('button', { type: 'button', class: 'lp-btn', onclick: () => { resetFilters(); render(); } }, '清空筛选')
      )
    );
  }

  function filteredPapers() {
    const q = state.search.trim().toLowerCase();
    return state.papers.filter((p) => {
      const y = (p.publishedAt || '').slice(0, 4) || (p.year ? String(p.year) : '');
      if (state.year && y !== state.year) return false;
      if (state.workflow && p.state !== state.workflow) return false;
      if (state.publication && p.publicationStatus !== state.publication) return false;
      if (q && !(String(p.title || '') + ' ' + String(p.authors || '')).toLowerCase().includes(q)) return false;
      return true;
    });
  }

  function emptyLibrary() {
    const [title, note] = roleGuidance();
    return h('section', { class: 'lp-no-items' },
      h('div', { class: 'lp-paper-icon', 'aria-hidden': 'true' }),
      h('h2', null, title), h('p', null, note));
  }

  function listBodyNode() {
    const papers = filteredPapers();
    if (!papers.length) return h('div', { class: 'lp-no-match' }, '没有符合条件的论文',
      h('button', { type: 'button', class: 'lp-btn', onclick: () => { resetFilters(); render(); } }, '查看全部'));
    return h('ul', { class: 'lp-list' }, papers.map((p) => h('li', null,
      state.capabilities.export ? h('input', {
        type: 'checkbox',
        'aria-label': '选择 ' + (p.title || '论文'),
        checked: state.selected.includes(p.id) ? true : undefined,
        onchange: (e) => { if (e.target.checked) { if (!state.selected.includes(p.id)) state.selected.push(p.id); } else state.selected = state.selected.filter((id) => id !== p.id); render(); }
      }) : null,
      h('button', { type: 'button', class: 'lp-item' + (state.detail && state.detail.id === p.id ? ' lp-item-active' : ''), onclick: () => selectPaper(p.id) },
        h('span', { class: 'lp-item-title' }, p.title || '未命名论文'),
        h('span', { class: 'lp-item-meta' }, [personText(p.owner, ''), (p.publishedAt || '').slice(0, 4) || (p.year ? String(p.year) : ''), WORKFLOW[p.state] || p.state].filter(Boolean).join(' · ')),
        h('span', { class: 'lp-item-flags' }, [p.number || '', p.publicationStatus ? PUBLICATION[p.publicationStatus] || p.publicationStatus : ''].filter(Boolean).join(' · '))
      )
    )));
  }

  function renderListOnly() {
    const host = document.getElementById('lp-list-body');
    if (host) host.replaceChildren(listBodyNode());
    const count = document.getElementById('lp-paper-count');
    if (count) count.textContent = recordCount();
    const active = [state.workflow, state.publication, state.year].filter(Boolean).length;
    const badge = document.getElementById('lp-filter-count');
    if (badge) badge.textContent = active ? ' ' + active : '';
  }

  function listNode() {
    return h('div', null, filters(), h('div', { id: 'lp-list-body' }, listBodyNode()));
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
      h('option', { value: a.uid, selected: a.uid === currentUid ? true : undefined }, personOptionLabel(a, state.advisors))
    ));
  }

  function downloadUrl(p, f) { return apiBase + '/papers/' + encodeURIComponent(p.id) + '/download?fileId=' + encodeURIComponent(f.fileId || ''); }

  function relativeFilePath(path, folder) {
    const full = String(path || '');
    if (folder && full.startsWith(folder + '/')) return full.slice(folder.length + 1);
    return full;
  }

  function fileGroups(p) {
    const all = Array.isArray(p.files) ? p.files : [];
    const buckets = new Map();
    for (const f of all) {
      const path = String(f.path || f.name || '');
      if (!path) continue;
      const top = path.split('/')[0];
      const folder = TEMPLATE_FOLDERS.includes(top) ? top : '';
      if (folder && path === folder) continue;
      if (!buckets.has(folder)) buckets.set(folder, []);
      buckets.get(folder).push(f);
    }
    return [...TEMPLATE_FOLDERS, ''].filter((folder) => buckets.has(folder)).map((folder) => {
      const entries = buckets.get(folder);
      const files = entries.filter((f) => !f.isDir);
      return { folder, label: folder ? (CATEGORY_LABELS[folder] || folder) : '其他', entries, files, size: files.reduce((sum, f) => sum + Number(f.size || 0), 0) };
    });
  }

  function shortUploadPath(path) {
    const full = String(path || '');
    const top = full.split('/')[0];
    if (TEMPLATE_FOLDERS.includes(top)) return (CATEGORY_LABELS[top] || top) + ' / ' + relativeFilePath(full, top);
    return full;
  }

  function fileRowNode(p, f, folder, writable, actions) {
    const full = String(f.path || f.name || '');
    const short = relativeFilePath(full, folder);
    const buttons = [];
    if (actions && !f.isDir) buttons.push(h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => openFile(p, f) }, '预览'));
    if (actions && !f.isDir) buttons.push(h('a', { class: 'lp-btn lp-btn-small', href: downloadUrl(p, f), download: (full || 'download').split('/').pop(), rel: 'noopener' }, '下载'));
    if (actions && writable) buttons.push(h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => editMaterial(p, 'rename', f) }, '移动或重命名'));
    if (actions && writable) buttons.push(h('button', { type: 'button', class: 'lp-btn lp-btn-small lp-btn-danger', onclick: () => editMaterial(p, 'delete', f) }, '删除'));
    return h('li', { class: 'lp-file-row' + (f.isDir ? ' lp-file-dir' : '') },
      h('div', { class: 'lp-file-main' },
        h('span', { class: 'lp-file-name', title: full }, (f.isDir ? '目录：' : '') + short),
        f.isDir ? null : h('span', { class: 'lp-file-size' }, fileSize(f.size)),
        h('details', { class: 'lp-file-full' }, h('summary', null, '完整路径'), h('code', null, full))
      ),
      buttons.length ? h('div', { class: 'lp-file-actions' }, buttons) : null
    );
  }

  function filesSection(p, writable, opts) {
    const o = opts || {};
    const prefix = o.prefix || 'lp';
    const showTitle = o.showTitle !== false;
    const showActions = o.actions !== false;
    const limit = Number(o.limit || 0);
    const pending = pendingUploads(p);
    const groups = fileGroups(p);
    let remaining = limit > 0 ? limit : Infinity;
    const shownGroups = [];
    let shownEntries = 0;
    for (const group of groups) {
      const entries = remaining > 0 ? group.entries.slice(0, remaining) : [];
      if (!entries.length) continue;
      shownGroups.push({ ...group, entries });
      shownEntries += entries.length;
      remaining -= entries.length;
      if (remaining <= 0) break;
    }
    const totalEntries = groups.reduce((sum, g) => sum + g.entries.length, 0);
    const fileInput = h('input', { id: prefix + '-file-input', type: 'file', multiple: true, class: 'lp-sr-only', onchange: (e) => handleInput(e.target, false) });
    const dirInput = h('input', {
      id: prefix + '-dir-input',
      type: 'file',
      multiple: true,
      webkitdirectory: true,
      directory: true,
      class: 'lp-sr-only',
      onchange: (e) => handleInput(e.target, true)
    });
    const restoreInput = h('input', { id: prefix + '-restore-input', type: 'file', class: 'lp-sr-only', onchange: (e) => handleRestoreInput(e.target) });
    const more = totalEntries > shownEntries ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => {
      if (typeof o.onMore === 'function') o.onMore();
      else {
        state.fileLimit = (state.wizard ? state.wizard.fileLimit : state.fileLimit || 50) + 100;
        if (state.wizard) { state.wizard.fileLimit = state.fileLimit; renderWizard(); } else render();
      }
    } }, '显示更多（已显示 ' + shownEntries + ' / ' + totalEntries + '）') : null;
    return h('section', { class: 'lp-section lp-materials' },
      showTitle ? h('h3', null, writable ? '论文材料' : '论文材料（只读）') : null,
      writable ? h('div', { class: 'lp-drop', ondragover: (e) => e.preventDefault(), ondrop: (e) => { e.preventDefault(); handleDrop(e.dataTransfer); } },
        h('p', null, '拖入文件或整个文件夹，保留目录结构'),
        h('div', { class: 'lp-upload-buttons' },
          h('button', { type: 'button', class: 'lp-btn', onclick: () => fileInput.click() }, '选择文件'),
          h('button', { type: 'button', class: 'lp-btn', onclick: () => dirInput.click() }, '选择文件夹'),
          h('button', { type: 'button', class: 'lp-btn', onclick: openImport }, '从网盘选取')
        ),
        fileInput, dirInput, restoreInput
      ) : (o.readonlyMessage === null ? null : h('p', { class: 'lp-readonly' }, o.readonlyMessage || '当前版本只读。')),
      writable ? h('div', { class: 'lp-secondary-actions' }, h('button', { type: 'button', class: 'lp-btn lp-btn-small lp-btn-quiet', onclick: () => editMaterial(p, 'mkdir') }, '新建目录')) : null,
      pending.length ? h('div', { class: 'lp-banner lp-banner-warn', role: 'alert' }, submitBlocker(p)) : null,
      pending.length ? h('ul', { class: 'lp-uploads' }, pending.map((u) => h('li', null,
        h('span', { class: 'lp-upload-path', title: u.targetPath }, shortUploadPath(u.targetPath) + ' · ' + uploadLabel(u) + (u.phase === 'failed' && u.registered ? ' · 已登记服务端，将取消服务端上传后放弃' : '')),
        u.phase === 'needs-file' ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => chooseRestore(u, prefix + '-restore-input') }, '重新选择文件') : null,
        u.phase === 'failed' ? h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => retryUpload(u) }, '重试') : null,
        (u.phase === 'failed' || u.phase === 'needs-file') ? h('button', { type: 'button', class: 'lp-btn lp-btn-small lp-btn-danger', onclick: () => abandonUpload(u) }, '放弃') : null
      ))) : null,
      shownGroups.length ? h('div', { class: 'lp-file-groups' }, shownGroups.map((group) =>
        h('section', { class: 'lp-file-group' },
          h('div', { class: 'lp-file-group-head' },
            h('strong', null, group.label),
            h('span', { class: 'lp-meta' }, group.files.length + ' 个文件' + (group.files.length ? ' · ' + fileSize(group.size) : ''))
          ),
          h('ul', { class: 'lp-files' }, group.entries.map((f) => fileRowNode(p, f, group.folder, writable, showActions)))
        )
      )) : h('p', { class: 'lp-empty' }, writable ? '还没有材料。请添加论文正文；缺少科研数据或代码时请说明原因。' : '暂无材料。'),
      more
    );
  }

  function detailNode() {
    if (!state.detail) return null;
    const p = state.detail;
    const advisor = p.advisor || {};
    const actions = Array.isArray(p.actions) ? p.actions : [];
    const actionNames = actions.map((a) => (typeof a === 'string' ? a : a.name));
    const actionButton = (name, text, primary) => {
      if (!actionNames.includes(name)) return null;
      return h('button', { type: 'button', class: 'lp-btn' + (primary ? ' lp-btn-primary' : ''), onclick: () => runAction(name) }, text);
    };
    const history = Array.isArray(p.history) ? p.history : [];
    const missing = Array.isArray(p.missingReasons) ? p.missingReasons : [];
    const returnInfo = latestReturnInfo(p);
    const editableNow = editable(p);
    const writable = canWrite(p) && !editableNow;
    const reviewMode = actionNames.includes('return') || actionNames.includes('approve');
    const ownerReview = p.state === 'review' && actionNames.includes('withdraw');
    const archived = p.state === 'archived';
    const fileNode = filesSection(p, writable, { readonlyMessage: null });
    const actionBar = h('div', { class: 'lp-actions' },
      editableNow && p.state === 'draft' ? h('button', { type: 'button', class: 'lp-btn lp-btn-primary', onclick: () => openWizard(p, 1) }, '继续编辑并提交') : null,
      editableNow && p.state === 'returned' ? h('button', { type: 'button', class: 'lp-btn', onclick: () => openWizard(p, 1) }, '编辑基本信息') : null,
      archived ? actionButton('revise', '创建新版本', true) : null,
      editableNow || archived ? null : actionButton('revise', '修订为新版本'),
      actionButton('return', '退回意见'),
      actionButton('approve', p.state === 'failed' ? '重试归档' : '确认通过', true),
      actionButton('withdraw', '撤回并编辑', true),
      actionButton('reassign', '改派导师'),
      state.capabilities.export ? h('a', { class: 'lp-btn', href: apiBase + '/export?paperId=' + encodeURIComponent(p.id), target: '_blank', rel: 'noopener' }, '单篇资料包') : null
    );
    const returnAlert = returnInfo ? h('section', { class: 'lp-return', role: 'alert' },
      h('h3', null, '导师退回，请补交后再提交'),
      h('p', { class: 'lp-meta' }, '退回人：' + returnInfo.actor + ' · ' + returnInfo.at + (returnInfo.version ? ' · 版本 ' + returnInfo.version : '')),
      h('p', { class: 'lp-return-reason' }, returnInfo.reason),
      actionNames.includes('submit') ? h('div', { class: 'lp-return-actions' }, h('button', { type: 'button', class: 'lp-btn lp-btn-primary', onclick: () => openWizard(p, 2) }, '补交并重新提交')) : null
    ) : null;
    const historyNode = history.length ? h('ol', { class: 'lp-history' }, history.map((item) => {
      const reason = item.reason ? ' · 意见：' + item.reason : '';
      return h('li', { class: item.action === 'return' ? 'lp-history-return' : '' }, [formatTime(item.at), personText(item.actor), actionText(item.action), item.version ? '版本 ' + item.version : '', reason].filter(Boolean).join(' · '));
    })) : h('p', { class: 'lp-empty' }, '暂无历史记录。');
    return h('article', { class: 'lp-detail', 'aria-label': '论文详情' },
      h('button', { type: 'button', class: 'lp-back', onclick: closeDetail }, '返回论文列表'),
      h('div', { class: 'lp-detail-head' },
        h('div', null,
          h('h2', { tabindex: '-1' }, draftValue(p, 'title', p.title || '未命名论文')),
          h('p', { class: 'lp-meta' }, [
            '提交人 ' + personText(p.owner, '账号不可用'), '导师 ' + personText(advisor, '待确认'),
            p.number || '', p.version ? '版本 ' + p.version : ''
          ].filter(Boolean).join(' · '))
        ),
        statusLine(p)
      ),
      returnAlert,
      !reviewMode && actionBar.childElementCount ? actionBar : null,
      ownerReview ? h('p', { class: 'lp-readonly' }, '审核通过前可撤回，已上传的材料会保留。') : null,
      archived && actionNames.includes('revise') ? h('p', { class: 'lp-readonly' }, '已归档的版本只读。补充材料请创建新版本。') : null,
      p.state === 'queued' ? h('p', { class: 'lp-readonly' }, '导师已通过，正在等待归档。') : null,
      missing.length ? h('div', { class: 'lp-missing', role: 'status' },
        h('strong', null, '缺项说明'), h('span', null, missing.join('、'))
      ) : null,
      reviewMode ? fileNode : null,
      reviewMode ? actionBar : null,
      h('dl', { class: 'lp-meta-grid' },
        h('div', null, h('dt', null, '作者'), h('dd', null, authorsText(p.authors))),
        h('div', null, h('dt', null, '发表'), h('dd', null, (PUBLICATION[p.publicationStatus] || p.publicationStatus || '—') + (p.publishedAt ? ' · ' + p.publishedAt : ''))),
        h('div', null, h('dt', null, '刊物/会议'), h('dd', null, p.venue || '—')),
        h('div', null, h('dt', null, 'DOI'), h('dd', null, p.doi || '—')),
        h('div', null, h('dt', null, '项目编号'), h('dd', null, p.project || '—')),
        h('div', null, h('dt', null, '备注'), h('dd', null, p.notes || '—')),
        archived ? h('div', null, h('dt', null, '备份状态'), h('dd', null, label(p.backupStatus, BACKUP))) : null
      ),
      !reviewMode ? fileNode : null,
      p.reviewIssue ? h('div', { class: 'lp-banner lp-banner-error' }, p.reviewIssue) : null,
      p.receiptStatus === 'invalid' ? h('div', { class: 'lp-banner lp-banner-error' }, '归档回执与送审记录不一致，请联系管理员核对。') : null,
      p.archiveFailure ? h('div', { class: 'lp-banner lp-banner-error' }, '归档失败：' + (p.archiveFailure.reason || '原因未记录') + ' · ' + formatTime(p.archiveFailure.at)) : null,
      h('section', { class: 'lp-section' },
        h('h3', null, '审核与版本历史'),
        historyNode,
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
      url && job.state === 'done' ? h('a', { class: 'lp-btn lp-btn-small', href: url, download: 'lab-papers-export' }, '下载导出文件') : null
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
    if (type === 'bundle' && state.selected.some(id => !state.papers.find(p => p.id === id))) {
      setError('列表已更新，请重新选择论文'); return;
    }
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
      state.exportJob = {
        id,
        state: created.state || created.status || 'queued',
        count: created.count,
        processed: created.processed || 0,
        downloadUrl: created.downloadUrl || '',
        message: created.message || ''
      };
      render();
      if (['done', 'failed'].includes(state.exportJob.state)) return;
      state.exportTimer = setTimeout(() => { void pollExport(id); }, 1000);
    } catch (e) { setError(e.message); }
  }

  function render() {
    if (!root) return;
    const focus = captureFocus();
    root.classList.toggle('lp-has-detail', Boolean(state.detail) && state.scope !== 'people');
    const header = renderHeader();
    const tabs = scopeTabs();
    let content;
    if (state.scope === 'students') {
      const names = state.students;
      content = state.loading ? h('p', { class: 'lp-meta' }, '正在读取学生名单…') :
        !names ? h('p', { class: 'lp-meta' }, '暂时无法读取学生名单，请刷新。') :
        !names.length ? h('p', { class: 'lp-meta' }, '还没有绑定学生。') :
        h('section', { 'aria-label': '我的学生' },
          h('p', { class: 'lp-meta' }, '共 ' + names.length + ' 人'),
          h('ul', { class: 'lp-students' }, names.map(name => h('li', null, name))));
    } else if (state.scope === 'people') {
      content = h('section', { class: 'lp-section' }, h('h2', null, '师生管理'), peopleNode());
    } else if (state.loading && !state.papers.length) {
      content = h('div', { class: 'lp-empty' }, '正在读取论文…');
    } else {
      const pane = state.papers.length ? h('section', { class: 'lp-list-pane', 'aria-label': '论文列表' }, listNode()) : null;
      content = !pane && !state.detail ? (state.error ? null : emptyLibrary()) : h('div', { class: 'lp-columns' },
        pane, state.detail ? h('section', { class: 'lp-detail-pane' }, detailNode()) : null
      );
    }
    const nodes = [header, tabs, content];
    if (state.exportJob) nodes.push(exportStatusNode());
    root.replaceChildren(...nodes.filter(Boolean));
    restoreFocus(focus);
    if (state.wizard) renderWizard();
  }

  function renderList() { render(); }

  async function loadMe() {
    const me = await api('/me');
    state.profile = me.profile || {};
    state.advisors = me.advisors || [];
    state.capabilities = me.capabilities || {};
    const target = new URLSearchParams(window.location.search).get('view');
    if (target === 'students' && state.profile.teacher) state.scope = 'students';
    else if (target === 'review' && state.capabilities.review) state.scope = 'review';
    else if (target === 'mine' && state.profile.student) state.scope = 'mine';
    else if (state.profile.admin) state.scope = 'all';
    else if (state.profile.teacher && state.capabilities.create !== true) state.scope = 'review';
  }

  let listSequence = 0, detailSequence = 0, peopleSequence = 0;
  async function loadList() {
    const request = ++listSequence;
    const scope = state.scope;
    state.loading = true; state.error = '';
    render();
    try {
      if (scope === 'students') {
        state.students = null;
        const me = await api('/me');
        if (request !== listSequence || state.scope !== scope) return false;
        state.students = me.profile?.teacher && Array.isArray(me.students) ? me.students : null;
        return true;
      }
      const all = []; let cursor = ''; let pages = 0;
      do {
        const params = ['scope=' + encodeURIComponent(scope), 'limit=100'];
        if (cursor) params.push('cursor=' + encodeURIComponent(cursor));
        const data = await api('/papers?' + params.join('&'));
        if (request !== listSequence || scope !== state.scope) return false;
        const items = Array.isArray(data.items) ? data.items : Array.isArray(data) ? data : [];
        all.push(...items); cursor = data.nextCursor || ''; pages += 1;
      } while (cursor && pages < 50);
      state.papers = all;
      state.total = all.length;
      state.selected = state.selected.filter(id => all.some(p => p.id === id));
      return true;
    } catch (e) {
      if (request === listSequence && scope === state.scope) state.error = e.message;
      return false;
    } finally {
      if (request === listSequence && scope === state.scope) { state.loading = false; render(); }
    }
  }

  async function refresh() {
    if (state.scope === 'people') { await loadPeople(); return; }
    const seq = detailSequence;
    if (await loadList() && state.detail && detailSequence === seq) await selectPaper(state.detail.id, true);
  }

  async function selectPaper(id, silent) {
    if (state.detail && state.detail.id !== id && hasDirtyDraft() && !window.confirm('当前论文有未保存的修改。切换论文会保留这份草稿但不会提交，确定继续？')) return;
    const request = ++detailSequence;
    const scope = state.scope;
    const revision = state.detail && state.detail.revision;
    const activeRequest = () => request === detailSequence && scope === state.scope
      && (!state.detail || state.detail.revision === revision);
    try {
      const response = await api('/papers/' + encodeURIComponent(id));
      if (!activeRequest()) return;
      state.detail = response;
      const w = wizardForPaper(state.detail);
      if (w && (state.detail.revision !== w.revision || (state.detail.version || 1) !== (w.version || 1))) markWizardConflict(w);
      hydrateUploads(state.detail);
      state.error = '';
    } catch (e) {
      if (!activeRequest()) return;
      state.error = e.message;
    }
    render();
    if (!silent && state.detail && state.detail.id === id) {
      root.scrollTo({ top: 0, behavior: 'instant' });
      root.querySelector('.lp-detail h2')?.focus({preventScroll:true});
    }
  }

  function closeDetail() {
    const selected = state.detail?.id;
    detailSequence++;
    state.detail = null;
    render();
    const index = filteredPapers().findIndex(p => p.id === selected);
    const item = root.querySelectorAll('.lp-item')[index];
    if (item) item.focus();
    else root.querySelector('#lp-search')?.focus();
  }

  function switchScope(scope) {
    if (state.scope === scope) return;
    if (hasDirtyDraft() && !window.confirm('当前论文有未保存的修改。切换范围会保留这份草稿，确定继续？')) return;
    listSequence++; detailSequence++; peopleSequence++;
    state.scope = scope; state.detail = null;
    state.selected = []; state.papers = []; state.total = 0;
    state.directoryQuery = ''; state.error = '';
    resetFilters();
    if (scope === 'people') { loadPeople(); } else { loadList(); }
  }

  const CATEGORY_LABELS = { '01-论文材料': '论文材料', '02-原始数据': '原始数据', '03-处理后数据': '处理后数据', '04-实验代码': '实验代码', '05-模型与参数': '模型与参数', '06-实验结果': '实验结果', '07-投稿与录用材料': '投稿与录用材料', '08-其他材料': '其他材料' };

  function parseReasons(list) {
    let data = '', code = ''; const others = [];
    for (const raw of Array.isArray(list) ? list : []) {
      const text = String(raw || '').trim(); if (!text) continue;
      const dm = text.match(/^\s*(数据|科研数据|data)\s*[:：]\s*(.*)$/iu);
      const cm = text.match(/^\s*(代码|实验代码|code)\s*[:：]\s*(.*)$/iu);
      if (dm) data = dm[2].trim(); else if (cm) code = cm[2].trim(); else others.push(text);
    }
    return { data, code, others };
  }

  function buildReasons(w) {
    const out = Array.isArray(w.otherReasons) ? [...w.otherReasons] : [];
    const data = String(w.missingData || '').trim(); const code = String(w.missingCode || '').trim();
    if (data) out.push('数据：' + data);
    if (code) out.push('代码：' + code);
    return out;
  }

  function specificReasonValid(value) {
    const text = String(value || '').trim();
    if (text.length < 2) return false;
    return !['不适用', '无', '没有', 'none', 'n/a', 'na', '不采集'].includes(text.toLowerCase());
  }

  function wizardAdvisors(p) {
    const map = new Map();
    const add = (a) => { if (a && a.uid) map.set(a.uid, a); };
    (state.advisors || []).forEach(add);
    if (p && p.advisor && p.advisor.uid) add(p.advisor);
    return Array.from(map.values());
  }

  function wizardForPaper(p) {
    const w = state.wizard;
    return w && p && w.paperId === p.id && (w.version || 1) === (p.version || 1) ? w : null;
  }

  function markWizardConflict(w, serverMessage) {
    if (!w) return;
    w.busy = false;
    w.error = '';
    w.conflict = { revision: w.revision, version: w.version || 1, serverMessage: serverMessage || '' };
    if (state.wizard === w) renderWizard();
  }

  function beginOwnMutation(w) {
    if (w) w.ownInFlight = (w.ownInFlight || 0) + 1;
  }

  function tryReconcileOwn(w) {
    if (!w || !w.paperId || w.conflict) return Promise.resolve();
    if (w.ownInFlight > 0) return Promise.resolve();
    if (!w.ownCount) return Promise.resolve();
    if (w.reconcilePromise) return w.reconcilePromise;
    w.reconcilePromise = (async () => {
      let attempts = 0;
      try {
        while (w.ownCount > 0 && attempts < 12) {
          if (w.ownInFlight > 0) return;
          attempts += 1;
          const detail = await api('/papers/' + w.paperId);
          if (w.ownInFlight > 0) return;
          if ((detail.version || 1) !== (w.version || 1)) { markWizardConflict(w); return; }
          const expected = Number(w.revision || 0) + w.ownCount;
          if (Number(detail.revision) === expected) {
            w.revision = Number(detail.revision);
            w.ownCount = 0;
            if (state.detail && state.detail.id === detail.id) state.detail = detail;
            hydrateUploads(detail);
            if (state.wizard === w) { render(); if (state.dialogKind === 'wizard') renderWizard(); }
            return;
          }
          if (Number(detail.revision) < expected) continue;
          markWizardConflict(w);
          return;
        }
        if (w.ownCount > 0) markWizardConflict(w);
      } catch (e) {
        w.error = '无法确认本次附件操作的版本：' + e.message;
        if (state.wizard === w && state.dialogKind === 'wizard') renderWizard();
      } finally {
        w.reconcilePromise = null;
      }
    })();
    return w.reconcilePromise;
  }

  function endOwnMutation(w, success) {
    if (!w) return Promise.resolve();
    w.ownInFlight = Math.max(0, (w.ownInFlight || 0) - 1);
    if (success) w.ownCount = (w.ownCount || 0) + 1;
    return tryReconcileOwn(w);
  }

  async function runOwnFileMutation(p, operation) {
    const w = wizardForPaper(p);
    if (w) beginOwnMutation(w);
    try {
      const result = await operation();
      if (w) await endOwnMutation(w, true);
      else await refresh();
      return result;
    } catch (e) {
      if (w) await endOwnMutation(w, false);
      throw e;
    }
  }

  function wizardFields(p) {
    if (!p) return {
      title: '',
      authors: state.profile ? personText(state.profile, '') : '',
      publicationStatus: 'planned',
      advisorUid: state.advisors.length === 1 ? state.advisors[0].uid : '',
      year: String(new Date().getFullYear()),
      publishedAt: '',
      venue: '',
      doi: '',
      project: '',
      notes: ''
    };
    const parsed = parseReasons(p.missingReasons || []);
    return {
      title: p.title || '',
      authors: (p.authors || []).join('，'),
      publicationStatus: p.publicationStatus || 'planned',
      advisorUid: p.advisor && p.advisor.uid || '',
      year: String(p.year || (p.publishedAt ? p.publishedAt.slice(0, 4) : new Date().getFullYear())),
      publishedAt: (p.publishedAt || '').slice(0, 10),
      venue: p.venue || '',
      doi: p.doi || '',
      project: p.project || '',
      notes: p.notes || '',
      missingData: parsed.data,
      missingCode: parsed.code,
      otherReasons: parsed.others
    };
  }

  function ensureDialogHost() {
    let host = document.getElementById('lab-papers-dialog-host');
    if (host) return host;
    host = document.createElement('div'); host.id = 'lab-papers-dialog-host'; host.className = 'lp-dialog-host';
    (root.parentElement || document.body).appendChild(host);
    return host;
  }

  function openDialog(title, content, opts) {
    const options = opts || {};
    const host = ensureDialogHost();
    if (!state.wizard && !state.dialogKind) state.dialogReturnFocus = document.activeElement;
    const dialog = h('dialog', { id: 'lab-papers-dialog', class: 'lp-dialog' + (options.class ? ' ' + options.class : '') },
      h('div', { class: 'lp-dialog-head' }, h('h2', null, title), h('button', { type: 'button', class: 'lp-dialog-close', 'aria-label': '关闭', onclick: () => closeDialog() }, '×')),
      h('div', { class: 'lp-dialog-body' }, content),
      options.footer ? h('div', { class: 'lp-dialog-footer' }, options.footer) : null
    );
    dialog.addEventListener('cancel', (e) => { e.preventDefault(); closeDialog(); });
    host.replaceChildren(dialog);
    state.dialogKind = options.wizard ? 'wizard' : 'generic';
    if (dialog.showModal) dialog.showModal(); else dialog.setAttribute('open', '');
    const focusTarget = dialog.querySelector('input:not([type=hidden]), textarea, select, button');
    if (focusTarget) focusTarget.focus();
    return dialog;
  }

  function closeDialog(force) {
    const dialog = document.getElementById('lab-papers-dialog');
    const kind = state.dialogKind;
    if (!force && dialog?.getAttribute('aria-busy') === 'true') return false;
    if (kind === 'wizard' && state.wizard && state.wizard.busy && !force) return false;
    if (kind === 'wizard' && !force && state.wizard && state.wizard.dirty) {
      if (!window.confirm('还有未保存的内容，确定关闭？草稿中已保存的材料不会丢失。')) return false;
    }
    if (dialog) dialog.remove();
    state.dialogKind = null;
    if (kind === 'wizard') {
      state.wizard = null;
      if (state.dialogReturnFocus && typeof state.dialogReturnFocus.focus === 'function') state.dialogReturnFocus.focus();
      state.dialogReturnFocus = null;
    } else if (state.wizard) {
      state.dialogKind = 'wizard';
      showWizardDialog();
    } else if (state.dialogReturnFocus && typeof state.dialogReturnFocus.focus === 'function') {
      state.dialogReturnFocus.focus(); state.dialogReturnFocus = null;
    }
    return true;
  }

  function showWizardDialog() {
    if (!state.wizard) return;
    const host = ensureDialogHost();
    if (!state.dialogReturnFocus) state.dialogReturnFocus = document.activeElement;
    const dialog = h('dialog', { id: 'lab-papers-dialog', class: 'lp-dialog lp-wizard' },
      h('div', { class: 'lp-dialog-head' }, h('h2', null, '新建论文'), h('button', { type: 'button', class: 'lp-dialog-close', 'aria-label': '关闭', onclick: () => closeDialog() }, '×')),
      h('div', { class: 'lp-dialog-body', id: 'lp-wizard-body' }),
      h('div', { class: 'lp-dialog-footer', id: 'lp-wizard-footer' })
    );
    dialog.addEventListener('cancel', (e) => { e.preventDefault(); closeDialog(); });
    host.replaceChildren(dialog);
    state.dialogKind = 'wizard';
    if (dialog.showModal) dialog.showModal(); else dialog.setAttribute('open', '');
    renderWizard();
    const first = dialog.querySelector('textarea, input:not([type=hidden]), select');
    if (first) first.focus();
  }

  function openWizard(paper, step) {
    const existing = Boolean(paper);
    if (existing) { state.detail = paper; hydrateUploads(paper); }
    const fields = wizardFields(paper);
    state.wizard = {
      paperId: paper ? paper.id : null,
      revision: paper ? paper.revision : 0,
      version: paper ? (paper.version || 1) : 1,
      ownCount: 0, ownInFlight: 0, reconcilePromise: null, conflict: false,
      step: step || 1, data: fields,
      missingData: fields.missingData || '', missingCode: fields.missingCode || '',
      otherReasons: fields.otherReasons || [],
      dirty: false, busy: false, error: '',
      saveState: paper ? 'saved' : 'unsaved', saveError: '',
      target: TEMPLATE_FOLDERS[0], fileLimit: 50, confirmLimit: 5,
    };
    state.dialogKind = 'wizard';
    showWizardDialog();
  }

  function openCreate() { openWizard(null, 1); }

  function wizardPayload(w) {
    const authors = String(w.data.authors || '').split(/[,，\n]+/).map((x) => x.trim()).filter(Boolean);
    const year = Number(w.data.year) || (w.data.publishedAt ? Number(String(w.data.publishedAt).slice(0, 4)) : new Date().getFullYear());
    return {
      title: String(w.data.title || '').trim(),
      authors,
      advisorUid: String(w.data.advisorUid || ''),
      publicationStatus: String(w.data.publicationStatus || 'planned'),
      year,
      publishedAt: String(w.data.publishedAt || '') || null,
      venue: String(w.data.venue || ''),
      doi: String(w.data.doi || ''),
      project: String(w.data.project || ''),
      notes: String(w.data.notes || ''),
      missingReasons: buildReasons(w)
    };
  }

  function clearWizardError(w) {
    if (!w || !w.error) return;
    w.error = '';
    const node = document.querySelector('#lab-papers-dialog .lp-wizard-error');
    if (node) node.remove();
  }

  function markWizardDirty(w) {
    if (!w) return;
    w.dirty = true;
    if (w.saveState !== 'failed' && w.saveState !== 'saving') w.saveState = 'unsaved';
    w.saveError = '';
    updateWizardSaveStatus(w);
  }

  function updateWizardInput(w, e) { if (e.target && e.target.name) { w.data[e.target.name] = e.target.value; markWizardDirty(w); clearWizardError(w); } }

  function readWizardForm(w) {
    const form = document.getElementById('lp-wizard-form');
    if (!form) return;
    for (const el of Array.from(form.elements)) {
      if (!el.name || el.type === 'file' || el.type === 'submit') continue;
      w.data[el.name] = el.value;
    }
  }

  function wizardSteps(step) {
    const labels = ['基本信息', '上传材料', '确认送审'];
    const nodes = [];
    labels.forEach((label, i) => {
      const n = i + 1;
      nodes.push(h('li', { class: 'lp-step' + (n === step ? ' lp-step-active' : '') + (n < step ? ' lp-step-done' : '') }, h('span', { class: 'lp-step-num' }, n < step ? h('span', { class: 'lp-step-check', 'aria-label': '已完成' }) : String(n)), h('span', null, label)));
      if (i < labels.length - 1) nodes.push(h('li', { class: 'lp-step-line' + (step > n ? ' lp-step-line-done' : ''), 'aria-hidden': 'true' }));
    });
    return h('ol', { class: 'lp-steps', 'aria-label': '提交步骤' }, nodes);
  }

  function wizardAdvisorNode(w, p) {
    const list = wizardAdvisors(p);
    if (!list.length) return h('div', { class: 'lp-banner lp-banner-warn' }, '尚未绑定导师。可先保存草稿，送审前请联系管理员绑定。');
    if (list.length === 1) {
      const a = list[0];
      w.data.advisorUid = a.uid;
      return h('div', { class: 'lp-advisor-single' }, h('span', { class: 'lp-avatar' }, personText(a, '?').slice(0, 1)), h('span', null, personOptionLabel(a, list)));
    }
    const current = list.find((a) => a.uid === w.data.advisorUid) || null;
    const unique = list.filter((a) => !isAmbiguousPerson(a, list));
    const ambiguous = list.filter((a) => isAmbiguousPerson(a, list));
    const warning = ambiguous.length ? h('div', { class: 'lp-banner lp-banner-warn' }, '有 ' + ambiguous.length + ' 位导师姓名相同，现有可信资料无法仅凭姓名区分；已隐藏这些选项，避免盲选。请联系管理员在“师生管理”核实账号并改派后再选择。') : null;
    if (current && isAmbiguousPerson(current, list)) {
      return h('div', { class: 'lp-advisor-block' }, warning, h('div', { class: 'lp-advisor-single' }, h('span', { class: 'lp-avatar' }, personText(current, '?').slice(0, 1)), h('span', null, personOptionLabel(current, list) + '（保持当前绑定；如需更换请联系管理员）')));
    }
    if (!unique.length) return h('div', { class: 'lp-advisor-block' }, warning, h('p', { class: 'lp-meta' }, '可先保存草稿，正式送审前必须由管理员完成可核实的导师绑定。'));
    return h('div', { class: 'lp-advisor-block' }, warning, h('select', { name: 'advisorUid', onchange: (e) => { updateWizardInput(w, e); renderWizard(); } }, h('option', { value: '' }, '请选择导师'), unique.map((a) => { const o = h('option', { value: a.uid }, personOptionLabel(a, list)); o.selected = w.data.advisorUid === a.uid; return o; })));
  }

  function wizardBasicNode(w, p) {
    const statusOptions = Object.entries(PUBLICATION);
    const pub = h('select', { name: 'publicationStatus', onchange: (e) => { updateWizardInput(w, e); renderWizard(); } }, statusOptions.map(([v, t]) => { const o = h('option', { value: v }, t); o.selected = w.data.publicationStatus === v; return o; }));
    const field = (labelText, name, attrs) => h('label', null, labelText, h('input', { name, value: w.data[name] || '', oninput: (e) => updateWizardInput(w, e), ...(attrs || {}) }));
    const published = w.data.publicationStatus === 'published';
    return h('form', { id: 'lp-wizard-form', class: 'lp-form', inert: w.busy ? '' : null, onsubmit: (e) => { e.preventDefault(); nextBasic(); } },
      h('label', null, '论文标题 *', h('textarea', { name: 'title', rows: '2', required: true, oninput: (e) => updateWizardInput(w, e) }, w.data.title || '')),
      h('label', null, '全部作者 *', h('input', { name: 'authors', required: true, value: w.data.authors || '', oninput: (e) => updateWizardInput(w, e) })),
      h('p', { class: 'lp-meta' }, '按署名顺序填写，用逗号分隔。'),
      h('div', { class: 'lp-form-row' },
        h('label', null, '发表状态 *', pub),
        h('label', null, '审核导师', wizardAdvisorNode(w, p))
      ),
      published ? h('label', null, '发表日期 *', h('input', { name: 'publishedAt', type: 'date', value: w.data.publishedAt || '', required: true, oninput: (e) => updateWizardInput(w, e) })) : null,
      h('details', { class: 'lp-more' }, h('summary', null, '补充信息'), h('div', { class: 'lp-more-body' },
        field('刊物/会议', 'venue'), field('DOI', 'doi'), field('项目编号', 'project'), field('发表年份', 'year', { type: 'number', min: '1900', max: String(new Date().getFullYear()) }), h('label', null, '备注', h('textarea', { name: 'notes', rows: '3', oninput: (e) => updateWizardInput(w, e) }, w.data.notes || ''))
      ))
    );
  }

  function wizardErrorNode(w) {
    if (w.conflict) {
      return h('div', { class: 'lp-banner lp-banner-error lp-conflict', role: 'alert' },
        h('strong', null, '当前编辑或核对已失效'),
        h('p', null, '论文已被其他页面、附件操作或改派更新；你正在看的是修订 ' + w.conflict.revision + '，正式送审绑定的是该修订。为避免送出未经核对的内容，系统没有自动刷新、覆盖或重试。'),
        h('p', { class: 'lp-meta' }, '请重新加载页面，核对最新标题、导师、附件和修订后再继续。当前输入不会自动提交，草稿中已保存的材料不会丢失。'),
        h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => { window.location.reload(); } }, '重新加载页面')
      );
    }
    return w.error ? h('div', { class: 'lp-banner lp-banner-error lp-wizard-error', role: 'alert' }, w.error) : null;
  }

  function isWizardConflict(e) {
    return Boolean(e && (e.status === 409 || e.code === 'conflict' || e.code === 'state_conflict'));
  }

  async function awaitOwnWrites(w) {
    if (w && w.reconcilePromise) await w.reconcilePromise;
    else if (w && w.ownCount && !w.ownInFlight) await tryReconcileOwn(w);
    return !(w && w.conflict);
  }

  function wizardFooter(w, note, buttons) {
    return [h('div', { class: 'lp-dialog-footer-note' }, note), h('div', { class: 'lp-dialog-actions', 'data-step': w.step }, buttons)];
  }

  function wizardUploadInfo(p) {
    const pending = p ? pendingUploads(p) : [];
    const active = pending.filter((u) => !['failed', 'needs-file'].includes(u.phase));
    const failed = pending.filter((u) => u.phase === 'failed');
    const needsFile = pending.filter((u) => u.phase === 'needs-file');
    return { pending, active, failed, needsFile };
  }

  function wizardSavePresentation(w, p) {
    const uploads = wizardUploadInfo(p);
    let state = w.saveState || 'unsaved';
    if (w.conflict) return { state: 'failed', label: '需重新核对（未保存/未提交）' };
    if (w.dirty && state === 'saved') state = 'unsaved';
    let label = state === 'saving' ? '保存中…' : state === 'saved' ? '已保存' : state === 'failed' ? '保存失败' : (w.paperId ? '有未保存修改' : '未保存');
    if (state === 'unsaved' && w.paperId && !w.dirty) label = '未保存';
    if (state === 'failed' && w.dirty) label += '（有未保存修改）';
    const uploadText = [];
    if (uploads.active.length) uploadText.push('附件上传中');
    if (uploads.failed.length) uploadText.push('附件上传失败');
    if (uploads.needsFile.length) uploadText.push('附件待恢复');
    if (uploads.pending.length) label += '；' + uploadText.join('、') + '（未全部保存）';
    return { state, label };
  }

  function wizardSaveStatusNode(w, p) {
    const status = wizardSavePresentation(w, p);
    return h('p', { class: 'lp-save-status lp-save-' + status.state, 'data-state': status.state, role: 'status', 'aria-live': 'polite' }, h('strong', null, status.label), p ? h('span', { class: 'lp-save-version' }, '版本 ' + (p.version || 1)) : null);
  }

  function updateWizardSaveStatus(w) {
    if (!w || state.wizard !== w || state.dialogKind !== 'wizard') return;
    const dialog = document.getElementById('lab-papers-dialog'); if (!dialog) return;
    const current = dialog.querySelector('.lp-save-status'); if (!current) return;
    const p = w.paperId && state.detail && state.detail.id === w.paperId ? state.detail : null;
    current.replaceWith(wizardSaveStatusNode(w, p));
  }

  function renderWizard() {
    const w = state.wizard; if (!w) return;
    const dialog = document.getElementById('lab-papers-dialog');
    if (!dialog || state.dialogKind !== 'wizard') return;
    const title = w.step === 3 ? '确认送审' : w.step === 2 ? '上传论文材料' : (w.paperId ? '编辑论文' : '新建论文');
    const heading = dialog.querySelector('.lp-dialog-head h2'); if (heading) heading.textContent = title;
    const body = dialog.querySelector('.lp-dialog-body'); const footer = dialog.querySelector('.lp-dialog-footer');
    if (!body || !footer) return;
    const stepChanged = w.renderedStep !== w.step; w.renderedStep = w.step;
    const close = dialog.querySelector('.lp-dialog-close'); if (close) close.disabled = Boolean(w.busy);
    body.inert = Boolean(w.busy);
    const statusPaper = w.paperId && state.detail && state.detail.id === w.paperId ? state.detail : null;
    body.replaceChildren(...[wizardSteps(w.step), wizardErrorNode(w), wizardSaveStatusNode(w, statusPaper)].filter(Boolean));
    if (stepChanged) body.scrollTop = 0;
    let note = '', buttons = [];
    if (w.step === 1) {
      body.append(wizardBasicNode(w, w.paperId ? state.detail : null));
      note = '下一步会保存草稿。';
      buttons = [
        h('button', { type: 'button', class: 'lp-btn', disabled: w.busy, onclick: () => closeDialog() }, '取消'),
        h('button', { type: 'button', class: 'lp-btn', disabled: w.busy || Boolean(w.conflict), onclick: () => saveDraftNow(false) }, '保存草稿'),
        h('button', { type: 'button', class: 'lp-btn lp-btn-primary', disabled: w.busy || Boolean(w.conflict), onclick: nextBasic, 'aria-label': '下一步，上传材料' }, '下一步')
      ];
    } else {
      const p = state.detail;
      if (!p) { body.append(h('div', { class: 'lp-banner lp-banner-error' }, '草稿尚未创建，请返回第一步。')); }
      else if (w.step === 2) {
        body.append(wizardMaterialsNode(w, p));
        note = '论文材料不会发布到公共库。';
        const waiting = pendingUploads(p).length > 0;
        buttons = [
          h('button', {
            type: 'button', class: 'lp-btn', disabled: w.busy || waiting,
            onclick: () => {
              if (w.busy || pendingUploads(state.detail).length) return;
              readMaterialsFields(w);
              w.step = 1;
              w.error = '';
              renderWizard();
            }
          }, '上一步'),
          h('button', { type: 'button', class: 'lp-btn', disabled: w.busy || Boolean(w.conflict) || wizardUploadInfo(p).active.length > 0, onclick: () => saveDraftNow(false) }, '保存草稿'),
          h('button', { type: 'button', class: 'lp-btn lp-btn-primary', disabled: w.busy || Boolean(w.conflict), onclick: nextMaterials, 'aria-label': '下一步，核对材料' }, '下一步')
        ];
      } else {
        body.append(wizardConfirmNode(w, p));
        note = '审核前可撤回修改，通过后只读。';
        const disabled = w.busy || Boolean(w.conflict);
        buttons = [
          h('button', { type: 'button', class: 'lp-btn', disabled: w.busy, onclick: () => {
            if (w.busy) return;
            w.step = 2;
            w.error = '';
            renderWizard();
          } }, '上一步'),
          h('button', { type: 'button', class: 'lp-btn', disabled, onclick: () => saveDraftNow(true) }, '保存并退出'),
          h('button', { type: 'button', class: 'lp-btn lp-btn-primary', disabled, onclick: submitWizard }, '提交审核')
        ];
      }
    }
    footer.replaceChildren(...wizardFooter(w, note, buttons));
  }

  function readMaterialsFields(w) {
    const d = document.getElementById('lp-missing-data'); const c = document.getElementById('lp-missing-code');
    const beforeData = w.missingData || '', beforeCode = w.missingCode || '';
    if (d) w.missingData = d.value;
    if (c) w.missingCode = c.value;
    if ((d && w.missingData !== beforeData) || (c && w.missingCode !== beforeCode)) markWizardDirty(w);
  }

  function categoryFiles(p, category) { return (p.files || []).filter((f) => !f.isDir && String(f.path || '').startsWith(category + '/')); }

  // File pickers, local uploads and folder creation share one destination per draft.
  function uploadTarget(p) {
    return wizardForPaper(p)?.target || TEMPLATE_FOLDERS[0];
  }

  function materialDestination(p, target, onChange, moving, labelText) {
    const folders = new Set(TEMPLATE_FOLDERS);
    const counts = new Map();
    for (const file of p.files || []) {
      const path = file.path;
      if (!path) continue;
      const top = path.split('/')[0];
      if (!file.isDir) counts.set(top, (counts.get(top) || 0) + 1);
      if (moving?.isDir && (path === moving.path || path.startsWith(moving.path + '/'))) continue;
      // A dropped folder may have child files without a separate directory entry.
      const parts = path.split('/');
      if (!file.isDir) parts.pop();
      for (let i = 1; i <= parts.length; i++) folders.add(parts.slice(0, i).join('/'));
    }

    const category = h('select', { name: 'category' });
    const subdir = h('select', { name: 'folder' });
    const location = h('label', { class: 'lp-field' }, h('span', null, '子目录'), subdir);
    const top = target.split('/')[0];
    const categories = TEMPLATE_FOLDERS.slice();
    // Older records occasionally hold a file outside the eight categories.
    if (!categories.includes(top)) categories.push('');
    for (const dir of categories) {
      const name = dir ? CATEGORY_LABELS[dir] : '其他';
      const count = !moving && labelText ? '（' + (counts.get(dir) || 0) + '）' : '';
      category.append(h('option', { value: dir }, name + count));
    }
    category.value = TEMPLATE_FOLDERS.includes(top) ? top : '';

    function populate(preferred) {
      const base = category.value;
      const options = [...folders].filter(path => base
        ? path.startsWith(base + '/')
        : !TEMPLATE_FOLDERS.includes(path.split('/')[0]));
      subdir.replaceChildren(h('option', { value: base }, '当前分类下'));
      for (const path of options.sort((a, b) => a.localeCompare(b, 'zh-CN'))) {
        subdir.append(h('option', { value: path }, relativeFilePath(path, base)));
      }
      location.hidden = options.length === 0;
      subdir.value = options.includes(preferred) ? preferred : base;
      onChange(subdir.value);
    }

    category.addEventListener('change', () => populate(category.value));
    subdir.addEventListener('change', () => onChange(subdir.value));
    populate(target);
    return h('div', { class: 'lp-category-head' },
      h('label', { class: 'lp-field' }, h('span', null, labelText || '材料类别'), category),
      location
    );
  }

  function wizardMaterialsNode(w, p) {
    const dataFiles = categoryFiles(p, '02-原始数据'); const codeFiles = categoryFiles(p, '04-实验代码');
    const allFiles = (p.files || []).filter((f) => !f.isDir);
    const allBytes = allFiles.reduce((sum, f) => sum + Number(f.size || 0), 0);
    const reasonNode = h('div', { class: 'lp-section' },
      h('h4', null, '缺项说明'),
      dataFiles.length ? h('p', { class: 'lp-meta' }, '已附原始数据。') : h('label', { class: 'lp-field' }, h('span', null, '原始数据缺项说明 *'), h('textarea', { id: 'lp-missing-data', rows: '2', oninput: (e) => { w.missingData = e.target.value; markWizardDirty(w); clearWizardError(w); } }, w.missingData || '')),
      codeFiles.length ? h('p', { class: 'lp-meta' }, '已附实验代码。') : h('label', { class: 'lp-field' }, h('span', null, '实验代码缺项说明 *'), h('textarea', { id: 'lp-missing-code', rows: '2', oninput: (e) => { w.missingCode = e.target.value; markWizardDirty(w); clearWizardError(w); } }, w.missingCode || '')),
      (w.otherReasons || []).length ? h('div', { class: 'lp-reason-box' }, h('strong', null, '既有其他说明（保留）'), h('div', null, w.otherReasons.join('；'))) : null,
      h('p', { class: 'lp-meta' }, '没有原始数据或实验代码时请分别说明原因，例如“理论研究无数据”“仅理论证明”；材料会随论文归档，不会公开到数据集或模型库。')
    );
    return h('div', null,
      h('div', { class: 'lp-wizard-context' }, h('h3', null, p.title || '未命名论文'), h('span', { class: 'lp-meta lp-wizard-revision' }, '版本 ' + (w.version || 1) + ' · 修订 ' + w.revision)),
      materialDestination(p, w.target, value => { w.target = value; }, null, '材料类别（上传到）'),
      h('div', { class: 'lp-materials-head' }, h('h3', null, '已添加'), h('span', { class: 'lp-meta' }, '共 ' + allFiles.length + ' 个文件' + (allFiles.length ? ' · ' + fileSize(allBytes) : ''))),
      filesSection(p, true, { prefix: 'lpw', showTitle: false, limit: w.fileLimit || 50, onMore: () => { w.fileLimit = Number(w.fileLimit || 50) + 50; renderWizard(); } }),
      reasonNode
    );
  }

  function wizardConfirmNode(w, p) {
    const candidates = wizardAdvisors(p);
    const advisor = p.advisor || (candidates.length === 1 ? candidates[0] : null);
    const authors = (p.authors || []).map((a) => personText(a, '')).filter(Boolean).join('，');
    const nonDirs = (p.files || []).filter((f) => !f.isDir);
    const totalBytes = nonDirs.reduce((sum, f) => sum + Number(f.size || 0), 0);
    const dataFiles = categoryFiles(p, '02-原始数据'); const codeFiles = categoryFiles(p, '04-实验代码');
    const reasonBoxes = [];
    if (!dataFiles.length) reasonBoxes.push(h('div', { class: 'lp-reason-box' }, h('strong', null, '未附原始数据'), h('div', null, w.missingData || '未填写说明')));
    if (!codeFiles.length) reasonBoxes.push(h('div', { class: 'lp-reason-box' }, h('strong', null, '未附实验代码'), h('div', null, w.missingCode || '未填写说明')));
    (w.otherReasons || []).forEach((r) => reasonBoxes.push(h('div', { class: 'lp-reason-box' }, h('strong', null, '其他说明'), h('div', null, r))));
    return h('div', null,
      h('div', { class: 'lp-confirm-block' },
        h('h4', null, p.title || '未命名论文'),
        h('p', { class: 'lp-meta' }, [authors, PUBLICATION[p.publicationStatus] || p.publicationStatus].filter(Boolean).join(' · ')),
        h('p', { class: 'lp-meta' }, '版本 ' + (w.version || 1) + ' · 修订 ' + w.revision),
        h('dl', { class: 'lp-confirm-meta' },
          h('div', null, h('dt', null, '审核导师'), h('dd', null, advisor ? personOptionLabel(advisor, candidates) : '未绑定导师（送审前必须绑定）')),
          h('div', null, h('dt', null, '材料总数'), h('dd', null, nonDirs.length + ' 个文件 · ' + fileSize(totalBytes)))
        ),
        h('div', { class: 'lp-confirm-block' },
          h('h4', null, '材料清单'),
          filesSection(p, false, {
            prefix: 'lpc',
            showTitle: false,
            actions: false,
            readonlyMessage: null,
            limit: w.confirmLimit || 5,
            onMore: () => { w.confirmLimit = Number(w.confirmLimit || 5) + 20; renderWizard(); }
          })
        ),
        reasonBoxes.length ? h('div', { class: 'lp-confirm-block' }, h('h4', null, '缺项说明'), reasonBoxes) : null
      )
    );
  }

  function readCurrentWizardFields(w) {
    if (w.step === 1) readWizardForm(w);
    else if (w.step === 2) readMaterialsFields(w);
  }

  function validateDraftBasics(w) {
    const authors = String(w.data.authors || '').split(/[,，\n]+/).map((x) => x.trim()).filter(Boolean);
    if (!String(w.data.title || '').trim()) { w.error = '保存草稿需要论文标题'; return false; }
    if (!authors.length) { w.error = '保存草稿需要至少一位作者；按署名顺序填写，多个姓名用逗号分隔'; return false; }
    return true;
  }

  async function saveDraftNow(exit) {
    const w = state.wizard; if (!w || w.busy || w.conflict) return;
    readCurrentWizardFields(w);
    const p = w.paperId && state.detail && state.detail.id === w.paperId ? state.detail : null;
    if (w.step === 2 && p && wizardUploadInfo(p).active.length) {
      w.error = '附件仍在上传，请等待附件处理或重试/放弃失败项后再保存草稿。';
      renderWizard();
      return;
    }
    if (!validateDraftBasics(w)) { renderWizard(); return; }
    w.busy = true; w.saveState = 'saving'; w.saveError = ''; w.error = ''; renderWizard();
    try {
      if (!(await awaitOwnWrites(w))) return;
      const payload = wizardPayload(w);
      if (!w.paperId) {
        const created = await api('/papers', { method: 'POST', body: payload });
        w.paperId = created.id; w.revision = created.revision; w.version = created.version || 1;
        state.detail = created; state.scope = 'mine'; hydrateUploads(created);
        if (payload.missingReasons.length) {
          const saved = await api('/papers/' + created.id + '/save', { method: 'POST', body: { revision: created.revision, ...payload } });
          w.revision = saved.revision; state.detail = saved;
        }
      } else {
        const saved = await api('/papers/' + w.paperId + '/save', { method: 'POST', body: { revision: w.revision, ...payload } });
        w.revision = saved.revision; state.detail = saved;
      }
      w.dirty = false; w.saveState = 'saved'; w.saveError = ''; w.busy = false; w.error = '';
      await loadList();
      if (exit) closeDialog(); else renderWizard();
    } catch (e) {
      if (isWizardConflict(e)) markWizardConflict(w, e.message);
      else {
        w.busy = false; w.saveState = 'failed'; w.saveError = e.message; w.error = '保存失败：' + e.message;
        renderWizard();
      }
    }
  }

  async function nextBasic() {
    const w = state.wizard; if (!w || w.busy || w.conflict) return;
    readWizardForm(w);
    const authors = String(w.data.authors || '').split(/[,，\n]+/).map((x) => x.trim()).filter(Boolean);
    if (!String(w.data.title || '').trim()) { w.error = '论文标题必填'; renderWizard(); return; }
    if (!authors.length) { w.error = '至少填写一位作者；按署名顺序填写，多个姓名用逗号分隔'; renderWizard(); return; }
    if (w.data.publicationStatus === 'published' && !/^\d{4}-\d{2}-\d{2}$/.test(String(w.data.publishedAt || ''))) { w.error = '已发表论文必须填写有效发表日期'; renderWizard(); return; }
    w.busy = true; w.saveState = 'saving'; w.saveError = ''; w.error = ''; renderWizard();
    try {
      if (!(await awaitOwnWrites(w))) return;
      const payload = wizardPayload(w);
      if (!w.paperId) {
        const created = await api('/papers', { method: 'POST', body: payload });
        w.paperId = created.id; w.revision = created.revision; w.version = created.version || 1; state.detail = created; state.scope = 'mine'; hydrateUploads(created);
        if (payload.missingReasons.length) { const saved = await api('/papers/' + created.id + '/save', { method: 'POST', body: { revision: created.revision, ...payload } }); w.revision = saved.revision; state.detail = saved; }
      } else {
        const saved = await api('/papers/' + w.paperId + '/save', { method: 'POST', body: { revision: w.revision, ...payload } });
        w.revision = saved.revision; state.detail = saved;
      }
      w.step = 2; w.dirty = false; w.saveState = 'saved'; w.saveError = ''; w.busy = false; w.error = '';
      await loadList(); renderWizard();
    } catch (e) {
      if (isWizardConflict(e)) markWizardConflict(w, e.message);
      else { w.busy = false; w.saveState = 'failed'; w.saveError = e.message; w.error = e.message; renderWizard(); }
    }
  }

  async function saveWizardMeta(w) {
    const p = state.detail; if (!p) throw new Error('草稿尚未创建');
    if (!(await awaitOwnWrites(w))) { const err = new Error('当前编辑已失效，请重新加载页面'); err.status = 409; err.code = 'conflict'; throw err; }
    const saved = await api('/papers/' + p.id + '/save', { method: 'POST', body: { revision: w.revision, ...wizardPayload(w) } });
    w.revision = saved.revision; state.detail = saved; w.dirty = false;
    return saved;
  }

  async function nextMaterials() {
    const w = state.wizard; if (!w || w.busy || w.conflict) return;
    if (w.reconcilePromise || (w.ownCount && !w.ownInFlight)) {
      w.busy = true; renderWizard();
      if (!(await awaitOwnWrites(w))) return;
      w.busy = false; renderWizard();
    }
    readMaterialsFields(w);
    const p = state.detail; if (!p) { w.error = '草稿尚未创建'; renderWizard(); return; }
    const pending = submitBlocker(p); if (pending) { w.error = pending; renderWizard(); return; }
    if (!categoryFiles(p, '01-论文材料').length) { w.error = '送审前至少需要一份论文材料（论文正文）。'; renderWizard(); return; }
    if (!categoryFiles(p, '02-原始数据').length && !specificReasonValid(w.missingData)) { w.error = '未附原始数据，请填写具体的原始数据缺项说明（不能只写“无”）。'; renderWizard(); return; }
    if (!categoryFiles(p, '04-实验代码').length && !specificReasonValid(w.missingCode)) { w.error = '未附实验代码，请填写具体的实验代码缺项说明（不能只写“无”）。'; renderWizard(); return; }
    w.busy = true; w.saveState = 'saving'; w.saveError = ''; w.error = ''; renderWizard();
    try { if (!(await awaitOwnWrites(w))) return; await saveWizardMeta(w); w.step = 3; w.saveState = 'saved'; w.saveError = ''; w.busy = false; renderWizard(); }
    catch (e) {
      if (isWizardConflict(e)) markWizardConflict(w, e.message);
      else { w.busy = false; w.saveState = 'failed'; w.saveError = e.message; w.error = e.message; renderWizard(); }
    }
  }

  async function submitWizard() {
    const w = state.wizard; if (!w || w.busy || w.conflict) return;
    if (w.reconcilePromise || (w.ownCount && !w.ownInFlight)) {
      w.busy = true; renderWizard();
      if (!(await awaitOwnWrites(w))) return;
      w.busy = false; renderWizard();
    }
    const p = state.detail; if (!p) { w.error = '草稿尚未创建'; renderWizard(); return; }
    const pending = submitBlocker(p); if (pending) { w.error = pending; renderWizard(); return; }
    if (!categoryFiles(p, '01-论文材料').length) { w.error = '送审前至少需要一份论文材料（论文正文）。'; renderWizard(); return; }
    if (!p.advisor || !p.advisor.uid) { w.error = '尚未绑定导师。请返回第一步选择导师，或联系管理员绑定。'; renderWizard(); return; }
    const dataFiles = categoryFiles(p, '02-原始数据'), codeFiles = categoryFiles(p, '04-实验代码');
    if (!dataFiles.length && !specificReasonValid(w.missingData)) { w.error = '未附原始数据，请填写具体的原始数据缺项说明。'; renderWizard(); return; }
    if (!codeFiles.length && !specificReasonValid(w.missingCode)) { w.error = '未附实验代码，请填写具体的实验代码缺项说明。'; renderWizard(); return; }
    w.busy = true; w.error = ''; renderWizard();
    try {
      const id = p.id;
      if (!(await awaitOwnWrites(w))) return;
      await api('/papers/' + id + '/submit', { method: 'POST', body: { revision: w.revision } });
      closeDialog(true);
      state.scope = 'mine';
      await loadList();
      await selectPaper(id, true);
      root.scrollTo({ top: 0, behavior: 'auto' });
    } catch (e) {
      if (isWizardConflict(e)) markWizardConflict(w, e.message);
      else { w.busy = false; w.error = e.message; renderWizard(); }
    }
  }


  function withdrawDialog(p) {
    const form = h('form', { class: 'lp-form', onsubmit: async (e) => {
      e.preventDefault();
      const submit = e.target.querySelector('button[type=submit]');
      if (submit) { submit.disabled = true; submit.textContent = '撤回中…'; }
      try {
        const latest = await api('/papers/' + p.id + '/withdraw', { method: 'POST', body: { revision: p.revision } });
        closeDialog();
        state.detail = latest;
        await refresh();
        openWizard(state.detail, 1);
      } catch (err) {
        closeDialog();
        if (err.status === 409) {
          await refresh();
          setError('撤回未完成：论文的状态或修订已变化，已重新读取。请核对最新内容后再决定是否撤回，系统不会自动撤回或送审。');
        } else {
          setError('撤回失败：' + err.message);
        }
      }
    } },
      h('p', { class: 'lp-meta' }, '论文将移出导师待审核列表，回到草稿。版本和附件都会保留，修改后请重新送审。'),
      h('p', { class: 'lp-meta' }, '当前论文：' + personText(p.title, '未命名论文') + ' · 版本 ' + (p.version || 1)),
      h('div', { class: 'lp-dialog-actions' },
        h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '暂不撤回'),
        h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认撤回并编辑')
      )
    );
    openDialog('撤回并编辑', form);
  }

  function reasonDialog(title, labelText, onSubmit, required) {
    const must = required !== false;
    const form = h('form', { class: 'lp-form', onsubmit: (e) => { e.preventDefault(); const reason = String(new FormData(e.target).get('reason') || '').trim(); if (must && !reason) return; onSubmit(reason); } },
      h('label', null, labelText + (must ? ' *' : '（可选）'), h('textarea', { name: 'reason', rows: '3', required: must })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认'))
    );
    openDialog(title, form);
  }

  async function runAction(name) {
    const p = state.detail;
    if (!p) return;
    if (name === 'withdraw') { withdrawDialog(p); return; }
    if (name === 'reassign') {
      if (state.capabilities.directory && !state.people.length) await loadPeople();
      await reassignDialog(p);
      return;
    }
    if (name === 'submit') { const blocker = submitBlocker(p); if (blocker) { setError(blocker); return; } }
    if (name === 'return' || name === 'revise') {
      const isRevise = name === 'revise';
      reasonDialog(isRevise ? (p.state === 'archived' ? '为已归档论文创建新版本' : '修订论文') : '退回论文', isRevise ? '新版本说明' : '退回原因', async (reason) => {
        try { await api('/papers/' + p.id + '/' + name, { method: 'POST', body: { revision: p.revision, reason } }); closeDialog(); if (isRevise) clearDraft(p.id); await refresh(); }
        catch (e) { closeDialog(); setError(e.message); }
      }, !isRevise);
      return;
    }
    try {
      if (name === 'save' || name === 'submit') { setError('请使用三步提交窗口编辑和送审。'); return; }
      await api('/papers/' + p.id + '/' + name, { method: 'POST', body: { revision: p.revision } });
      await refresh();
    } catch (e) { setError(e.message); }
  }

  async function reassignDialog(p) {
    let options = Array.isArray(p.advisors) ? p.advisors : [];
    if (!options.length) { const row = (state.people || []).find((x) => x.uid === (p.owner && p.owner.uid)); if (row && Array.isArray(row.advisors)) options = row.advisors; }
    if (!options.length && p.advisor && p.advisor.uid) options = [p.advisor];
    if (!options.length) { setError('该学生当前没有已绑定导师，无法改派'); return; }
    const ambiguous = options.filter((a) => isAmbiguousPerson(a, options));
    if (p.advisor && isAmbiguousPerson(p.advisor, options)) {
      openDialog('改派导师', h('div', { class: 'lp-form' },
        h('div', { class: 'lp-banner lp-banner-warn' }, '当前导师姓名与其他候选相同，现有资料无法仅凭姓名区分。为避免改错，请在可信账号目录核实身份并先维护师生关系；本页不提供盲选。'),
        h('p', { class: 'lp-meta' }, '当前绑定保持为：' + personOptionLabel(p.advisor, options) + '（如需更换请先由管理员核实）')
      ));
      return;
    }
    const visible = options.filter((a) => !isAmbiguousPerson(a, options));
    if (!visible.length) { setError('当前导师姓名无法区分，请管理员核实账号后先维护师生关系'); return; }
    const form = h('form', { class: 'lp-form', onsubmit: async (e) => {
      e.preventDefault(); const d = new FormData(e.target); const advisorUid = String(d.get('advisorUid') || ''); const reason = String(d.get('reason') || '').trim();
      if (!advisorUid || !reason) return;
      try { await api('/papers/' + p.id + '/reassign', { method: 'POST', body: { revision: p.revision, advisorUid, reason } }); closeDialog(); await refresh(); }
      catch (err) { closeDialog(); setError(err.message); }
    } },
      ambiguous.length ? h('div', { class: 'lp-banner lp-banner-warn' }, '有 ' + ambiguous.length + ' 位导师姓名相同，现有资料无法仅凭姓名区分；已隐藏同名选项。请先在可信账号目录核实身份，避免盲选。') : null,
      h('label', null, '当前绑定导师（仅可改派给该学生已绑定导师）*', h('select', { name: 'advisorUid', required: true }, visible.map((a) => { const o = h('option', { value: a.uid }, personOptionLabel(a, options)); if (p.advisor && a.uid === p.advisor.uid) o.selected = true; return o; }))),
      h('label', null, '改派原因 *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认改派'))
    );
    openDialog('改派导师', form);
  }

  function openFile(p, f) {
    const url = downloadUrl(p, f);
    window.open(url, '_blank', 'noopener');
  }

  function editMaterial(p, action, item) {
    if (!canWrite(p)) { setError('当前材料只读'); return; }
    const wizard = wizardForPaper(p);
    if (wizard) readMaterialsFields(wizard);
    const deleting = action === 'delete';
    const kind = !item || item.isDir ? '目录' : '文件';
    const title = deleting ? '删除' + kind : item ? '移动或重命名' : '新建目录';
    const original = item ? item.path : '';
    const parts = original.split('/');
    const basename = parts.pop();
    let target = item ? parts.join('/') : uploadTarget(p);
    const name = h('input', { type: 'text', name: 'name', value: basename, required: true, autocomplete: 'off' });
    const message = h('div', { class: 'lp-banner lp-banner-error', role: 'alert', hidden: true });
    const cancel = h('button', { type: 'button', class: 'lp-btn', onclick: () => closeDialog() }, '取消');
    const submit = h('button', {
      type: 'submit', class: 'lp-btn ' + (deleting ? 'lp-btn-danger' : 'lp-btn-primary')
    }, deleting ? '删除' : item ? '保存' : '创建');
    const form = h('form', { class: 'lp-form' },
      deleting ? h('p', { class: 'lp-remove-path' }, shortUploadPath(original)) : [
        h('label', { class: 'lp-field' }, h('span', null, kind + '名'), name),
        materialDestination(p, target, value => { target = value; }, item)
      ],
      message,
      h('div', { class: 'lp-dialog-actions' }, cancel, submit)
    );
    const dialog = openDialog(title, form, { class: 'lp-material-editor' });
    const close = dialog.querySelector('.lp-dialog-close');
    dialog.setAttribute('aria-label', title);
    if (deleting) cancel.focus();
    else {
      name.focus();
      const dot = basename.lastIndexOf('.');
      name.setSelectionRange(0, item && !item.isDir && dot > 0 ? dot : basename.length);
    }

    function error(text) {
      message.textContent = text;
      message.hidden = false;
    }

    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (submit.disabled) return;
      const value = name.value.trim();
      const path = target ? target + '/' + value : value;
      if (!deleting) {
        if (!value || value.includes('/') || value.includes('..') || value === '.') {
          error('请填写单个名称，位置可在下方选择。');
          name.focus();
          return;
        }
        if (path === original) { closeDialog(); return; }
      }

      const body = item ? { fileId: item.fileId } : {};
      if (!deleting) body.path = path;
      if (item?.isDir && pendingUploads(p).some(upload => upload.targetPath?.startsWith(original + '/'))) {
        error('目录中还有未完成的上传，请先完成或取消上传。');
        return;
      }
      const routes = { mkdir: '/files/mkdir', rename: '/files/rename', delete: '/files/delete' };
      const activeTarget = uploadTarget(p);
      close.disabled = cancel.disabled = submit.disabled = true;
      message.hidden = true;
      dialog.setAttribute('aria-busy', 'true');
      try {
        await runOwnFileMutation(p, () => api('/papers/' + p.id + routes[action], { method: 'POST', body }));
        if (wizard && wizard === state.wizard) {
          if (!item) wizard.target = path;
          else if (item.isDir && (activeTarget === original || activeTarget.startsWith(original + '/'))) {
            wizard.target = deleting ? target : path + activeTarget.slice(original.length);
          }
        }
        if (dialog.isConnected) closeDialog(true);
      } catch (err) {
        error(err.message);
      } finally {
        close.disabled = cancel.disabled = submit.disabled = false;
        dialog.removeAttribute('aria-busy');
      }
    });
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
    return uploadTarget(state.detail) + (rel ? '/' + rel : '/' + (entry.name || 'imported'));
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
    const res = await fetch(davUrl(path), {
      method: 'PROPFIND',
      credentials: 'same-origin',
      headers: { Depth: '1', 'Content-Type': 'application/xml', ...(requestToken ? { requesttoken: requestToken } : {}) },
      body
    });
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
    const label = document.getElementById('lp-dav-path-label'); if (label) label.textContent = (state.davSource === 'personal' ? '个人文件' : state.davSource === 'datasets' ? '公共数据集' : '公共模型') + ' / ' + state.davPath;
    renderImportList();
  }

  async function importNode(nodeId, targetPath) {
    const p = state.detail; if (!p) return;
    const n = Number(nodeId);
    if (!Number.isInteger(n) || n <= 0) throw new Error('文件没有有效的 oc:fileid');
    await api('/papers/' + p.id + '/files/import', { method: 'POST', body: { nodeId: n, path: targetPath } });
  }

  async function importDavFile(entry) {
    if (!state.detail || !canWrite(state.detail)) { setError('当前状态材料只读'); return; }
    try {
      const p = state.detail;
      await runOwnFileMutation(p, () => importNode(entry.fileId, importTarget(entry)));
      state.davFailures = state.davFailures.filter((x) => !x.includes(entry.name));
      renderImportList();
    } catch (e) {
      state.davFailures.push(entry.name + '：' + e.message); renderImportList();
    }
  }

  async function importDavDirectory(path) {
    if (!state.detail || !canWrite(state.detail)) { setError('当前状态材料只读'); return; }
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
      try { const p = state.detail; await runOwnFileMutation(p, () => importNode(entry.fileId, importTarget(entry))); if (state.wizard && state.wizard.conflict) break; }
      catch (e) { state.davFailures.push(entry.name + '：' + e.message); renderImportList(); }
    }
    renderImportList();
  }

  async function openImport() {
    const p = state.detail; if (!p || !canWrite(p)) { setError('当前状态材料只读'); return; }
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
        h('p', { class: 'lp-meta' }, 'Documents 是个人 Nextcloud 空间；草稿、审核快照和正式档案在独立私有空间，不需要手工建目录。这里只枚举你当前选择且有权限的目录；每个文件使用 Nextcloud oc:fileid 导入，不要求手填节点编号。'),
        h('div', { id: 'lp-dav-list', class: 'lp-dav-list' }, '正在读取…'),
        h('div', { id: 'lp-dav-failures', class: 'lp-banner lp-banner-warn', role: 'status' })
      );
    openDialog('从个人文件或公共库选择', content);
    await browseDav();
  }

  function handleInput(input, directory) {
    if (!state.detail || !canWrite(state.detail)) { setError('当前状态材料只读'); return; }
    const files = Array.from(input.files || []);
    const entries = files.map((file) => ({ file, path: (directory && file.webkitRelativePath) ? file.webkitRelativePath : file.name }));
    enqueueUploads(entries);
    input.value = '';
  }

  async function handleDrop(dataTransfer) {
    if (!state.detail || !canWrite(state.detail)) { setError('当前状态材料只读'); return; }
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
    enqueueUploads(entries);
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

  function uploadId() { return 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8); }

  function enqueueUploads(entries) {
    const p = state.detail; if (!p || !entries.length) return;
    if (!canWrite(p)) { setError('当前状态材料只读'); return; }
    const targetDir = uploadTarget(p);
    const queue = currentUploads(p);
    const items = entries.map((entry) => {
      const name = (entry.file && entry.file.name) || (entry.path || 'upload').split('/').pop();
      const relative = entry.path || name;
      const targetPath = targetDir && !relative.startsWith(targetDir + '/') ? targetDir + '/' + relative : relative;
      return {
        id: uploadId(),
        paperId: p.id,
        version: p.version || 1,
        targetPath,
        name,
        size: (entry.file && entry.file.size) || 0,
        file: entry.file,
        phase: 'queued',
        status: '排队中',
        registered: false,
        uploadId: null,
        priorUploadId: null,
        chunkSize: null,
        offset: 0,
        sha256: null,
        expectedSha: null,
        error: '',
        abandoned: false,
        needsFile: false
      };
    });
    queue.push(...items);
    for (const item of items) persistItem(item);
    render();
    for (const item of items) void processUpload(item);
  }

  function hydrateUploads(p) {
    if (!p) return;
    const queue = currentUploads(p);
    for (const record of recordsFor(p)) {
      if (queue.some((x) => x.id === record.id)) continue;
      if (fileInPaper(p, { targetPath: record.targetPath, size: record.size, sha256: record.sha256, expectedSha: record.sha256 })) { removePersisted(record.id); continue; }
      queue.push({
        id: record.id,
        paperId: p.id,
        version: p.version || 1,
        targetPath: record.targetPath,
        name: record.name || record.targetPath.split('/').pop(),
        size: Number(record.size || 0),
        sha256: record.sha256 || null,
        expectedSha: record.sha256 || null,
        uploadId: null,
        priorUploadId: record.uploadId || null,
        offset: Number(record.offset || 0),
        registered: Boolean(record.uploadId),
        phase: 'needs-file',
        status: record.uploadId ? '待恢复：已登记服务端，请重新选择同一文件以续传' : '待恢复：请重新选择同一文件',
        file: null,
        needsFile: true,
        error: '',
        abandoned: false
      });
    }
  }

  function chooseRestore(item, inputId) {
    state.restoreItem = item;
    const input = document.getElementById(inputId || 'lp-restore-input');
    if (!input) { setError('当前无法启动文件选择'); return; }
    input.value = '';
    input.click();
  }

  function handleRestoreInput(input) {
    const item = state.restoreItem; const file = (input.files || [])[0]; state.restoreItem = null; input.value = '';
    if (!item || !file) return;
    if (!state.detail || state.detail.id !== item.paperId || (state.detail.version || 1) !== item.version) { setError('当前论文已切换，请回到原论文再选择文件'); return; }
    if (file.name !== item.name || file.size !== Number(item.size)) { setError('所选文件与待恢复记录不一致：需要 ' + item.name + '（' + item.size + ' 字节）'); persistItem(item); render(); return; }
    item.file = file; item.needsFile = false; item.phase = 'queued'; item.status = '等待恢复'; item.expectedSha = item.expectedSha || item.sha256; item.sha256 = null; item.uploadId = null; item.offset = 0; item.chunkSize = null; item.error = '';
    persistItem(item); render();
    void processUpload(item);
  }

  async function paperForItem(item) {
    return await api('/papers/' + encodeURIComponent(item.paperId));
  }

  async function finishUploadItem(item, isCurrent, wizardTracked) {
    item.error = ''; item.needsFile = false;
    removePersisted(item.id);
    if (isCurrent() && !wizardTracked) await refresh();
    item.phase = 'done'; item.status = '上传完成';
    if (isCurrent()) render();
  }

  async function processUpload(item) {
    if (!item || item.abandoned || item.phase === 'done') return;
    const paperId = item.paperId, version = item.version;
    const isCurrent = () => Boolean(state.detail && state.detail.id === paperId && (state.detail.version || 1) === version);
    const setPhase = (phase, status) => { item.phase = phase; item.status = status; if (isCurrent()) render(); };
    try {
      if (!item.file) throw new Error('请重新选择待恢复文件');
      if (!item.sha256) {
        setPhase('hashing', '计算摘要');
        item.sha256 = await sha256Hex(item.file);
        if (item.expectedSha && item.sha256 !== item.expectedSha) { const err = new Error('重新选择的文件与待恢复记录身份不一致'); err.code = 'identity_mismatch'; throw err; }
        persistItem(item);
      }
      const before = await paperForItem(item);
      if (fileInPaper(before, item)) { await finishUploadItem(item, isCurrent, false); return; }
      if (!item.uploadId) {
        setPhase('registering', '登记上传');
        const init = await api('/papers/' + encodeURIComponent(paperId) + '/files/init', { method: 'POST', body: { path: item.targetPath, size: item.file.size, sha256: item.sha256 } });
        item.uploadId = init.uploadId; item.registered = true;
        item.chunkSize = Number(init.chunkSize || 1024 * 1024); item.offset = Number(init.offset || 0);
        persistItem(item);
      }
      setPhase('uploading', '上传中');
      while (item.offset < item.file.size) {
        const end = Math.min(item.offset + item.chunkSize, item.file.size);
        const blob = item.file.slice(item.offset, end);
        const response = await api('/papers/' + encodeURIComponent(paperId) + '/files/chunk?uploadId=' + encodeURIComponent(item.uploadId) + '&offset=' + item.offset, { method: 'POST', body: blob });
        item.offset = Number(response && response.offset !== undefined ? response.offset : end);
        persistItem(item);
        setPhase('uploading', '已上传 ' + Math.round(item.offset / item.file.size * 100) + '%');
      }
      setPhase('verifying', '校验中');
      const ownWizard = wizardForPaper(state.detail);
      beginOwnMutation(ownWizard);
      try {
        await api('/papers/' + encodeURIComponent(paperId) + '/files/complete', { method: 'POST', body: { uploadId: item.uploadId, path: item.targetPath, size: item.file.size, sha256: item.sha256 } });
        await endOwnMutation(ownWizard, true);
      } catch (completeError) {
        let after = null;
        try { after = await paperForItem(item); } catch {}
        if (after && fileInPaper(after, item)) { await endOwnMutation(ownWizard, true); await finishUploadItem(item, isCurrent, Boolean(ownWizard)); return; }
        await endOwnMutation(ownWizard, false);
        throw completeError;
      }
      await finishUploadItem(item, isCurrent, Boolean(ownWizard));
    } catch (e) {
      if (e && e.code === 'identity_mismatch') {
        item.file = null; item.needsFile = true; item.phase = 'needs-file'; item.status = e.message; item.sha256 = null;
      } else {
        item.phase = 'failed'; item.status = '上传失败：' + e.message; item.registered = Boolean(item.uploadId || item.priorUploadId);
      }
      item.error = e.message || '上传失败';
      persistItem(item);
      if (isCurrent()) render();
    }
  }

  function retryUpload(item) {
    if (!item || item.phase !== 'failed') return;
    item.phase = 'queued'; item.status = '排队中'; item.error = '';
    if (state.detail && state.detail.id === item.paperId && (state.detail.version || 1) === item.version) render();
    void processUpload(item);
  }

  async function abandonUpload(item) {
    if (!item) return;
    const uploadId = item.uploadId || item.priorUploadId;
    if (uploadId) {
      if (!window.confirm('放弃已登记服务端的上传：' + item.targetPath + '？将调用取消接口清理未完成上传。')) return;
      try { await api('/papers/' + encodeURIComponent(item.paperId) + '/files/cancel', { method: 'POST', body: { uploadId } }); }
      catch (e) { if (e.status !== 404) { setError('取消服务端上传失败：' + e.message); return; } }
    } else {
      if (!window.confirm('放弃尚未登记的上传：' + item.targetPath + '？放弃后只能重新选择文件。')) return;
    }
    item.abandoned = true;
    removePersisted(item.id);
    const key = item.paperId + ':' + item.version;
    state.uploadQueues[key] = (state.uploadQueues[key] || []).filter((x) => x !== item);
    if (state.detail && state.detail.id === item.paperId && (state.detail.version || 1) === item.version) render();
  }

  function submitBlocker(p) {
    const pending = pendingUploads(p);
    if (!pending.length) return '';
    const needsFile = pending.filter((u) => u.phase === 'needs-file');
    const failed = pending.filter((u) => u.phase === 'failed');
    let next = '请等待上传完成，或对失败项点击“重试”';
    if (needsFile.length) next = '请对标注“待恢复”的文件点击“重新选择文件”，核对目标目录和文件身份后续传';
    if (failed.length) next += needsFile.length ? '；失败项可重试或确认放弃' : '；失败项可确认放弃；已登记项将取消服务端上传';
    return '还有 ' + pending.length + ' 个文件未完成上传：' + pending.map((u) => u.targetPath + '（' + uploadLabel(u) + '）').join('、') + '。' + next + '。';
  }

  async function loadPeople(append) {
    const request = ++peopleSequence;
    state.loading = true; render();
    try {
      const params = ['limit=50'];
      if (state.directoryQuery) params.push('query=' + encodeURIComponent(state.directoryQuery));
      if (append && state.peopleNext) params.push('cursor=' + encodeURIComponent(state.peopleNext));
      const data = await api('/directory?' + params.join('&'));
      if (request !== peopleSequence) return;
      const items = Array.isArray(data.items) ? data.items : Array.isArray(data) ? data : [];
      state.people = append ? state.people.concat(items) : items;
      state.peopleTotal = Number(data.total || state.people.length);
      state.peopleNext = data.nextCursor || null;
      state.error = '';
    } catch (e) {
      if (request === peopleSequence) { state.error = e.message; state.people = []; state.peopleNext = null; }
    } finally {
      if (request === peopleSequence) { state.loading = false; render(); }
    }
  }

  function peopleNode() {
    const search = h('div', { class: 'lp-filters' },
      h('label', { class: 'lp-field lp-field-inline' }, h('span', null, '搜索姓名或登录名'),
        h('input', {
          type: 'search',
          value: state.directoryQuery,
          onkeydown: (e) => { if (e.key === 'Enter') { state.directoryQuery = e.target.value; loadPeople(); } },
          onchange: (e) => { state.directoryQuery = e.target.value; loadPeople(); }
        })
      ),
      h('button', { type: 'button', class: 'lp-btn', onclick: () => loadPeople() }, '筛选'),
      h('span', { class: 'lp-count' }, '共 ' + (state.peopleTotal || state.people.length) + ' 个账号')
    );
    if (!state.people.length) return h('div', null, search, h('p', { class: 'lp-empty' }, '没有符合条件的账号。'));
    const rows = state.people.map((row) => h('tr', null,
      h('td', null, personText(row, '姓名待补')),
      h('td', null, (row.advisors || []).map((a) => personText(a, '姓名待补')).join('、') || '未指定'),
      h('td', null, h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => reassignPerson(row) }, '改派'))
    ));
    const thead = h('thead', null, h('tr', null,
      h('th', null, '学生'), h('th', null, '导师'), h('th', null, '操作')
    ));
    return h('div', null, search,
      h('table', { class: 'lp-table' }, thead, h('tbody', null, rows)),
      state.peopleNext ? h('button', { type: 'button', class: 'lp-btn', onclick: () => loadPeople(true) }, '加载更多') : null
    );
  }

  function reassignPerson(row) {
    const options = advisorChoices((row.advisors && row.advisors[0] && row.advisors[0].uid) || '');
    const selected = new Set((row.advisors || []).map((a) => a.uid));
    const ambiguous = options.filter((a) => isAmbiguousPerson(a, options));
    const selectedAmbiguous = ambiguous.filter((a) => selected.has(a.uid));
    if (selectedAmbiguous.length) {
      openDialog('编辑导师关系', h('div', { class: 'lp-form' },
        h('div', { class: 'lp-banner lp-banner-warn' }, '当前绑定导师中有姓名相同的账号，现有资料无法仅凭姓名区分。为避免改错或静默解绑，本页不提供盲选；请在可信账号目录核实身份后再维护。'),
        h('p', { class: 'lp-meta' }, '当前有 ' + selectedAmbiguous.length + ' 位同名导师需要核实。')
      ));
      return;
    }
    const visible = options.filter((a) => !isAmbiguousPerson(a, options));
    const form = h('form', { class: 'lp-form', onsubmit: async (e) => {
      e.preventDefault(); const d = new FormData(e.target); const select = e.target.querySelector('select[name=advisorUids]');
      const advisorUids = Array.from(select.selectedOptions).map((o) => o.value); const reason = String(d.get('reason') || '').trim();
      if (!advisorUids.length) { setError('至少保留一位导师'); return; }
      if (!reason) return;
      try { await api('/assign', { method: 'POST', body: { studentUid: row.uid, advisorUids, reason } }); closeDialog(); await loadPeople(); }
      catch (err) { closeDialog(); setError(err.message); }
    } },
      ambiguous.length ? h('div', { class: 'lp-banner lp-banner-warn' }, '有 ' + ambiguous.length + ' 位导师姓名相同，现有资料无法仅凭姓名区分；已隐藏同名选项。请先在可信账号目录核实身份，避免盲选。') : null,
      h('label', null, '导师集合（保留已绑定；可多选；不会静默覆盖） *', h('select', { name: 'advisorUids', multiple: true, size: '5', required: true }, visible.map((a) => { const o = h('option', { value: a.uid }, personOptionLabel(a, options)); o.selected = selected.has(a.uid); return o; }))),
      h('label', null, '变更原因 *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h('div', { class: 'lp-dialog-actions' }, h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'), h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '保存导师关系'))
    );
    openDialog('编辑导师关系', form);
  }

  root.addEventListener('dragover', (e) => { if (!state.detail || !canWrite(state.detail) || !e.target.closest('.lp-drop')) e.preventDefault(); });
  root.addEventListener('drop', (e) => { e.preventDefault(); if (!state.detail || !canWrite(state.detail)) { setError('当前状态材料只读，不能写入材料'); return; } if (!e.target.closest('.lp-drop')) setError('请拖到材料上传区域'); });
  window.addEventListener('beforeunload', stopExportPolling);
  window.addEventListener('beforeunload', (e) => { if (state.storageWarning && hasAnyPendingUploads()) { e.preventDefault(); e.returnValue = ''; } });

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
