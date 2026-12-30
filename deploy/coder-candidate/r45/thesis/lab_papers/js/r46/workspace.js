// Nextcloud includes this as a classic deferred script. Carry its cache key
// through to every module (also when Nextcloud is served under a subpath).
(async function () {
  'use strict';
  const root = document.getElementById('lab-papers-r46');
  if (!root || !(document.currentScript instanceof HTMLScriptElement)) return;
  const source = new URL(document.currentScript.src);
  function load(name) {
    const url = new URL(name + '.js', source);
    url.search = source.search;
    return import(url.href);
  }

  const modules = await Promise.all([
    load('paper'),
    load('checksum'),
    load('journal'),
    load('dialogs'),
    load('revisions'),
    load('classification'),
    load('uploads'),
    load('transfer'),
    load('selection'),
    load('dav'),
    load('imports'),
    load('draft'),
    load('pdfreader'),
    load('preview'),
    load('materials'),
    load('submission'),
    load('feedback'),
    load('editor'),
    load('directory'),
    load('exports'),
    load('activity'),
    load('decisions'),
    load('review'),
    load('views'),
  ]);
  const [
    paper,
    checksum,
    { createJournal },
    { createDialogs },
    { createRevisions },
    { createClassification },
    { createUploads },
    { createTransfers },
    selection,
    dav,
    { createImports },
    { createDraft },
    { configureReader },
    { previewPdf },
    { createMaterials },
    { createSubmission },
    { createFeedback },
    { createEditor },
    { createDirectory },
    { createExports },
    { createActivity },
    { createDecisions },
    { createReview },
    { createViews },
  ] = modules;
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
    notice: '',
    people: [],
    peopleNext: null,
    peopleTotal: 0,
    directoryQuery: '',
    exportJob: null,
    selected: new Map(),
    listStale: false,
    peopleSequence: 0,
    storageWarning: false,
    wizard: null,
    dialogKind: null,
    dialogReturnFocus: null,
    fileLimit: 50,
    composing: false,
  };

  // All events are scoped to this page. Dialogs and writes can request an editor
  // update even when the user closes one draft and opens another mid-request.
  const page = {
    api,
    ...createFeedback(paper),
    decide: createDecisions({ api, state }),
    captureFocus,
    restoreFocus,
    reportProgress: (item) => materials.reportProgress(item),
    apiBase,
    closeDetail,
    loadList,
    refresh,
    render,
    renderExport,
    requestToken,
    root,
    selectPaper,
    setError,
    state,
    switchScope,
  };
  const editorEvents = {
    renderWizard: () => editor.renderWizard(),
    resume: () => activity.resume(),
    markWizardDirty: (w) => editor.markWizardDirty(w),
    clearWizardError: (w) => editor.clearWizardError(w),
  };
  const journal = createJournal(page);
  const dialogs = createDialogs(page, paper, editorEvents);
  const revisions = createRevisions(
    page,
    editorEvents,
    { hydrateUploads: (p) => uploads.hydrateUploads(p) },
    paper,
  );
  const transfers = createTransfers(page, paper, revisions, journal, checksum);
  const classification = createClassification(page, paper, dialogs);
  const uploads = createUploads(page, paper, revisions, journal, transfers, selection, classification);
  const imports = createImports(page, revisions, paper, dialogs, dav);
  const draft = createDraft(page, paper, revisions, uploads, editorEvents, dialogs);
  const materials = createMaterials(
    page,
    paper,
    uploads,
    editorEvents,
    imports,
    revisions,
    draft,
    dialogs,
    classification,
    (url, name) => previewPdf(paper.h, configureReader, url, name),
  );
  const submission = createSubmission(paper, materials, editorEvents);
  const editor = createEditor(page, uploads, draft, paper, dialogs, submission);
  const directory = createDirectory(page, paper, dialogs);
  const exports = createExports(page, paper);
  const review = createReview(paper, page, dialogs, editor, directory);
  const views = createViews(paper, page, exports, editor, review, materials);
  const { detailNode, emptyLibrary, filteredPapers, listNode, renderHeader, resetFilters, scopeTabs } = views;
  const { canWrite, h } = paper;
  const { loadPeople, peopleNode } = directory;
  const { exportStatusNode, resumeExport, stopExportPolling } = exports;
  const { renderWizard } = editor;
  const { markWizardConflict, wizardForPaper } = revisions;
  const { hasAnyPendingUploads, hydrateUploads } = uploads;
  function captureFocus(container = root) {
    const active = document.activeElement;
    if (!active || !container.contains(active)) return null;
    const textField = active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement;
    return {
      container,
      id: active.id,
      name: active.getAttribute('name'),
      start: textField ? active.selectionStart : null,
      end: textField ? active.selectionEnd : null,
    };
  }
  function restoreFocus(info) {
    if (!info) return;
    let node = info.id ? document.getElementById(info.id) : null;
    if (!node && info.name) {
      try {
        node = info.container.querySelector('[name="' + CSS.escape(info.name) + '"]');
      } catch {
        node = null;
      }
    }
    if (!node || !info.container.contains(node)) return;
    node.focus({ preventScroll: true });
    if (
      (node instanceof HTMLTextAreaElement || node instanceof HTMLInputElement) &&
      typeof info.start === 'number'
    ) {
      try {
        node.setSelectionRange(info.start, info.end);
      } catch {}
    }
  }

  async function api(path, options) {
    const opts = options || {};
    const headers = new Headers();
    if (requestToken) headers.set('requesttoken', requestToken);
    /** @type {RequestInit} */
    const init = { method: opts.method || 'GET', credentials: 'same-origin', headers, cache: 'no-store' };
    if (opts.operation) headers.set('X-Lab-Paper-Operation', opts.operation);
    if (opts.body instanceof Blob) {
      init.body = opts.body;
      headers.set('Content-Type', 'application/octet-stream');
    } else if (opts.body !== undefined) {
      headers.set('Content-Type', 'application/json');
      init.body = JSON.stringify(opts.body);
    }
    let res, text, timer;
    if (opts.timeout) {
      const controller = new AbortController();
      init.signal = controller.signal;
      timer = window.setTimeout(() => controller.abort(), opts.timeout);
    }
    try {
      res = await fetch(apiBase + path, init);
      text = await res.text();
    } catch {
      throw new Error('网络连接中断，请检查网络后再试。');
    } finally {
      window.clearTimeout(timer);
    }
    let body = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = null;
    }
    if (!res.ok) {
      const message = body && body.error && body.error.message ? body.error.message : '请求失败，请稍后重试';
      throw Object.assign(new Error(message), { status: res.status, code: body?.error?.code || '' });
    }
    if (!body || !Object.prototype.hasOwnProperty.call(body, 'data')) {
      throw new Error('未收到完整回应，请刷新后重试');
    }
    return body.data;
  }

  function setError(message) {
    if (state.dialogKind === 'wizard' && state.wizard) {
      state.wizard.error = message;
      renderWizard();
      return;
    }
    state.error = message || '';
    render();
  }

  function render() {
    renderPage();
    if (state.wizard) renderWizard();
  }

  function renderPage() {
    const focus = captureFocus();
    root.classList.toggle('lp-has-detail', Boolean(state.detail) && state.scope !== 'people');
    const header = renderHeader();
    if (!state.profile) {
      root.replaceChildren(
        header,
        state.loading
          ? h('p', { role: 'status', class: 'lp-meta' }, '正在读取账号信息…')
          : h('button', { type: 'button', class: 'lp-btn', onclick: boot }, '重新读取账号'),
      );
      return;
    }
    const tabs = scopeTabs();
    let content;
    if (state.scope === 'students') {
      const names = state.students;
      content = state.loading
        ? h('p', { class: 'lp-meta' }, '正在读取学生名单…')
        : !names
          ? h('p', { class: 'lp-meta' }, '暂时无法读取学生名单，请刷新。')
          : !names.length
            ? h('p', { class: 'lp-meta' }, '还没有绑定学生。')
            : h(
                'section',
                { 'aria-label': '我的学生' },
                h('p', { class: 'lp-meta' }, '共 ' + names.length + ' 人'),
                h(
                  'ul',
                  { class: 'lp-students' },
                  names.map((name) => h('li', null, name)),
                ),
              );
    } else if (state.scope === 'people') {
      content = h('section', { class: 'lp-section' }, h('h2', null, '师生管理'), peopleNode());
    } else if (state.loading && !state.papers.length) {
      content = h('div', { class: 'lp-empty' }, '正在读取论文…');
    } else {
      const pane = state.papers.length
        ? h('section', { class: 'lp-list-pane', 'aria-label': '论文列表' }, listNode())
        : null;
      content =
        !pane && !state.detail
          ? state.error
            ? null
            : emptyLibrary()
          : h(
              'div',
              { class: 'lp-columns' },
              pane,
              state.detail ? h('section', { class: 'lp-detail-pane' }, detailNode()) : null,
            );
    }
    const status = h('div', { id: 'lp-export-notice' }, exportStatusNode());
    const activityStatus = h('div', { id: 'lp-activity', role: 'status' });
    root.replaceChildren(header, tabs, activityStatus, status, content);
    restoreFocus(focus);
  }

  // Polls must not tear down a file picker, active editor or search input.
  function renderExport() {
    const host = document.getElementById('lp-export-notice');
    if (host) host.replaceChildren(...[exportStatusNode()].filter(Boolean));
  }

  async function loadMe() {
    const me = await api('/me');
    if (!me.profile || me.capabilities?.active === false) throw new Error('当前账号暂时无法使用论文归档。');
    state.profile = me.profile;
    state.advisors = me.advisors || [];
    state.capabilities = me.capabilities || {};
    const target = new URLSearchParams(window.location.search).get('view');
    if (target === 'students' && state.profile.teacher) state.scope = 'students';
    else if (target === 'review' && state.capabilities.review) state.scope = 'review';
    else if (target === 'mine' && state.profile.student) state.scope = 'mine';
    else if (state.profile.admin) state.scope = 'all';
    else if (state.profile.teacher && state.capabilities.create !== true) state.scope = 'review';
  }

  let listSequence = 0,
    detailSequence = 0;
  const activity = createActivity(page, paper, {
    sequence: () => [listSequence, detailSequence].join('/'),
    renderPage,
    hasAnyPendingUploads,
    hydrateUploads,
  });

  async function loadList() {
    const request = ++listSequence;
    const scope = state.scope;
    state.loading = true;
    state.error = '';
    render();
    try {
      if (scope === 'students') {
        state.students = null;
        const me = await api('/me');
        if (request !== listSequence || state.scope !== scope) return false;
        state.students = me.profile?.teacher && Array.isArray(me.students) ? me.students : null;
        return true;
      }
      const all = await activity.readList(scope, () => request === listSequence && scope === state.scope);
      if (all === null || request !== listSequence || scope !== state.scope) return false;
      state.listStale = false;
      state.papers = all;
      state.total = all.length;
      return true;
    } catch (e) {
      if (request === listSequence && scope === state.scope) {
        state.listStale = true;
        state.error = e.message;
      }
      return false;
    } finally {
      if (request === listSequence && scope === state.scope) {
        state.loading = false;
        // The list response never changes the draft. Replacing the open
        // editor here detaches an active file picker or IME composition.
        renderPage();
      }
    }
  }

  async function refresh() {
    if (state.scope === 'people') {
      await loadPeople();
      return;
    }
    const seq = detailSequence;
    if (!(await loadList()) || !state.detail || detailSequence !== seq) return;
    // A withdrawn, returned or accepted paper leaves the advisor's inbox. Its
    // previous actions must disappear, including when another tab handled it.
    if (state.scope === 'review' && !state.papers.some((p) => p.id === state.detail.id)) {
      closeDetail();
      return;
    }
    await selectPaper(state.detail.id, true);
  }

  async function selectPaper(id, silent) {
    if (!silent) state.notice = '';
    const request = ++detailSequence;
    const scope = state.scope;
    const revision = state.detail && state.detail.revision;
    const activeRequest = () =>
      request === detailSequence &&
      scope === state.scope &&
      (!state.detail || state.detail.revision === revision);
    try {
      const response = await api('/papers/' + encodeURIComponent(id));
      if (!activeRequest()) return;
      state.detail = response;
      const w = wizardForPaper(state.detail);
      if (w && (state.detail.revision !== w.revision || (state.detail.version || 1) !== (w.version || 1)))
        markWizardConflict(w);
      hydrateUploads(state.detail);
      state.error = '';
    } catch (e) {
      if (!activeRequest()) return;
      if (state.detail?.id === id && [401, 403, 404].includes(e.status)) {
        const wizard = wizardForPaper(state.detail);
        if (wizard) markWizardConflict(wizard);
        state.detail = null;
      }
      state.error = e.message;
    }
    render();
    if (!silent && state.detail && state.detail.id === id) {
      root.scrollTo({ top: 0, behavior: 'instant' });
      const heading = root.querySelector('.lp-detail h2');
      if (heading instanceof HTMLElement) heading.focus({ preventScroll: true });
    }
  }

  function closeDetail() {
    const selected = state.detail?.id;
    detailSequence++;
    state.detail = null;
    render();
    const index = filteredPapers().findIndex((p) => p.id === selected);
    const item = root.querySelectorAll('.lp-item')[index];
    if (item instanceof HTMLElement) item.focus();
    else document.getElementById('lp-search')?.focus();
  }

  function switchScope(scope) {
    if (state.scope === scope) return;
    listSequence++;
    detailSequence++;
    state.peopleSequence++;
    state.scope = scope;
    state.notice = '';
    state.detail = null;
    state.selected.clear();
    state.papers = [];
    state.total = 0;
    state.directoryQuery = '';
    state.error = '';
    resetFilters();
    if (scope === 'people') {
      loadPeople();
    } else {
      loadList();
    }
  }

  root.addEventListener('dragover', (e) => {
    if (
      !state.detail ||
      !canWrite(state.detail) ||
      !(e.target instanceof Element && e.target.closest('.lp-drop'))
    )
      e.preventDefault();
  });
  root.addEventListener('drop', (e) => {
    e.preventDefault();
    if (!state.detail || !canWrite(state.detail)) {
      setError('当前状态材料只读，不能写入材料');
      return;
    }
    if (!(e.target instanceof Element && e.target.closest('.lp-drop'))) setError('请拖到材料上传区域');
  });
  window.addEventListener('pagehide', () => {
    if (state.exportJob?.id) stopExportPolling();
  });
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) resumeExport();
  });
  window.addEventListener('beforeunload', (e) => {
    const reason = document.querySelector('.lp-decision textarea[name="reason"]');
    if (
      state.wizard?.dirty ||
      (reason instanceof HTMLTextAreaElement && reason.value.trim()) ||
      (state.storageWarning && hasAnyPendingUploads())
    ) {
      e.preventDefault();
      e.returnValue = '';
    }
  });

  async function boot() {
    state.loading = true;
    state.error = '';
    render();
    try {
      await loadMe();
      await loadList();
    } catch (e) {
      state.error = e.message;
      state.loading = false;
      render();
    }
  }

  activity.start();
  await boot();
})().catch(() => {
  const root = document.getElementById('lab-papers-r46');
  if (!root) return;
  const retry = document.createElement('button');
  retry.type = 'button';
  retry.className = 'lp-btn';
  retry.textContent = '重新加载';
  retry.addEventListener('click', () => window.location.reload());
  root.setAttribute('role', 'alert');
  root.replaceChildren('论文归档暂时无法加载。', retry);
});
