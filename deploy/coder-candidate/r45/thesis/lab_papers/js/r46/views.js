export function createViews(
  {
    BACKUP,
    PUBLICATION,
    WORKFLOW,
    actionText,
    authorsText,
    canWrite,
    formatTime,
    h,
    label,
    latestReturnInfo,
    personText,
  },
  { apiBase, closeDetail, refresh, render, selectPaper, state, switchScope },
  { startExport, toggleSelection },
  { openCreate, openWizard },
  { runAction },
  { filesSection },
) {
  function statusLine(paper) {
    return h(
      'div',
      { class: 'lp-statuses' },
      h('span', { class: 'lp-chip lp-chip-state', 'data-phase': paper.state }, label(paper.state, WORKFLOW)),
    );
  }

  function roleGuidance() {
    const canCreate = state.profile && state.profile.student && state.capabilities.create !== false;
    if (state.scope === 'review') return ['没有待审核的论文', '学生送审后，材料会显示在这里。'];
    if (state.scope === 'all') return ['档案库暂无记录', '收到论文后，可以按年份查询。'];
    return [
      '还没有论文',
      canCreate ? '先保存草稿，备齐论文、数据和代码后再送审。' : '你提交的论文会显示在这里。',
    ];
  }

  function renderHeader() {
    const p = state.profile || {};
    const missingName = p.student && !p.named;
    const canExport = state.capabilities.export && state.scope !== 'people' && state.papers.length
      && !state.loading && !state.listStale;
    return h(
      'header',
      { class: 'lp-header' },
      h('h1', null, '论文归档'),
      h(
        'div',
        { class: 'lp-header-actions' },
        canExport
          ? h(
              'details',
              { class: 'lp-export-menu' },
              h(
                'summary',
                { class: 'lp-btn' },
                state.selected.size ? '导出 · 已选 ' + state.selected.size + ' 篇' : '导出',
              ),
              h(
                'div',
                null,
                [
                  ['ledger', '导出台账'],
                  ['audit', '审核记录'],
                  ['files', '文件清单'],
                  ['bundle', '批量资料包'],
                ].map(([type, name]) =>
                  h(
                    'button',
                    {
                      type: 'button',
                      class: 'lp-btn',
                      onclick: (e) => {
                        e.currentTarget.closest('details').open = false;
                        startExport(type, filteredPapers());
                      },
                    },
                    name,
                  ),
                ),
                state.selected.size
                  ? h(
                      'button',
                      {
                        type: 'button',
                        class: 'lp-btn',
                        onclick: () => {
                          state.selected.clear();
                          state.error = '';
                          render();
                        },
                      },
                      '清空选择',
                    )
                  : null,
              ),
            )
          : null,
        p.student && state.capabilities.create !== false
          ? h('button', { type: 'button', class: 'lp-btn lp-btn-primary', onclick: openCreate }, '新建论文')
          : null,
      ),
      missingName
        ? h(
            'div',
            { class: 'lp-banner lp-banner-warn', role: 'status' },
            '可以先保存草稿。送审前请联系管理员补录你的姓名，再重新登录网盘。',
          )
        : null,
      state.error
        ? h('div', { class: 'lp-banner lp-banner-error', role: 'alert' }, state.error)
        : state.notice
          ? h('div', { class: 'lp-banner lp-outcome', role: 'status' }, state.notice)
          : null,
      state.storageWarning
        ? h(
            'div',
            { class: 'lp-banner lp-banner-error', role: 'alert' },
            '无法保存上传进度。请先完成上传，再关闭或刷新页面。',
          )
        : null,
    );
  }

  function scopeTabs() {
    const p = state.profile || {};
    const tabs = p.student ? [{ id: 'mine', label: '我的论文' }] : [];
    if (p.teacher || p.admin || state.capabilities.review) tabs.push({ id: 'review', label: '待我审核' });
    if (p.teacher) tabs.push({ id: 'students', label: '我的学生' });
    if (p.admin || state.capabilities.manage) tabs.push({ id: 'all', label: '档案库' });
    if (p.admin || state.capabilities.directory) tabs.push({ id: 'people', label: '师生管理' });
    return h(
      'nav',
      { class: 'lp-tabs', 'aria-label': '论文范围' },
      tabs.map((tab) =>
        h(
          'button',
          {
            type: 'button',
            class: 'lp-tab' + (state.scope === tab.id ? ' lp-tab-active' : ''),
            'aria-pressed': String(state.scope === tab.id),
            onclick: () => (state.scope === tab.id ? refresh() : switchScope(tab.id)),
          },
          tab.label,
        ),
      ),
      h(
        'button',
        {
          type: 'button',
          class: 'lp-refresh',
          disabled: state.loading,
          title: '刷新当前列表',
          onclick: refresh,
        },
        '刷新',
      ),
    );
  }

  function resetFilters() {
    state.search = state.year = state.workflow = state.publication = '';
    state.filtersOpen = state.composing = false;
  }

  function recordCount() {
    const matches = filteredPapers().length;
    return matches === state.papers.length
      ? '共 ' + matches + ' 篇'
      : matches + ' / ' + state.papers.length + ' 篇';
  }

  function publicationYear(paper) {
    return paper.year == null ? '' : String(paper.year);
  }

  function filters() {
    // Keep an active filter visible if the last paper moves to a different year.
    // Never silently widen an administrator's export on refresh.
    const years = new Set(state.papers.map(publicationYear).filter(Boolean));
    if (state.year) years.add(state.year);
    const states = Object.keys(WORKFLOW);
    const pubs = Object.keys(PUBLICATION);
    const yearSelect = h('select', {
      onchange: (e) => {
        state.year = e.target.value;
        renderListOnly();
      },
    });
    yearSelect.append(h('option', { value: '' }, '全部年份'));
    for (const year of Array.from(years).sort().reverse()) {
      const option = h('option', { value: year }, year);
      option.selected = state.year === year;
      yearSelect.append(option);
    }
    const stateSelect = h('select', {
      onchange: (e) => {
        state.workflow = e.target.value;
        renderListOnly();
      },
    });
    stateSelect.append(h('option', { value: '' }, '全部流程'));
    states.forEach((s) => {
      const o = h('option', { value: s }, WORKFLOW[s]);
      o.selected = state.workflow === s;
      stateSelect.append(o);
    });
    const pubSelect = h('select', {
      onchange: (e) => {
        state.publication = e.target.value;
        renderListOnly();
      },
    });
    pubSelect.append(h('option', { value: '' }, '全部发表状态'));
    pubs.forEach((s) => {
      const o = h('option', { value: s }, PUBLICATION[s]);
      o.selected = state.publication === s;
      pubSelect.append(o);
    });
    const active = () => [state.workflow, state.publication, state.year].filter(Boolean).length;
    return h(
      'div',
      { class: 'lp-library-tools' },
      h(
        'div',
        { class: 'lp-search-row' },
        h('input', {
          id: 'lp-search',
          type: 'search',
          placeholder: '搜索标题或作者',
          value: state.search,
          'aria-label': '搜索标题或作者',
          oncompositionstart: () => {
            state.composing = true;
          },
          oncompositionend: (e) => {
            state.composing = false;
            state.search = e.target.value;
            renderListOnly();
          },
          oninput: (e) => {
            if (state.composing) return;
            state.search = e.target.value;
            renderListOnly();
          },
        }),
        h(
          'button',
          {
            id: 'lp-filter-button',
            type: 'button',
            class: 'lp-btn',
            'aria-controls': 'lp-filter-fields',
            'aria-expanded': String(state.filtersOpen),
            onclick: () => {
              state.filtersOpen = !state.filtersOpen;
              document
                .getElementById('lp-filter-button')
                .setAttribute('aria-expanded', String(state.filtersOpen));
              document.getElementById('lp-filter-fields').hidden = !state.filtersOpen;
            },
          },
          '筛选',
          h('span', { id: 'lp-filter-count' }, active() ? ' ' + active() : ''),
        ),
        h('span', { id: 'lp-paper-count', class: 'lp-count', 'aria-live': 'polite' }, recordCount()),
      ),
      h(
        'div',
        { class: 'lp-filters', id: 'lp-filter-fields', hidden: !state.filtersOpen },
        h('label', { class: 'lp-field' }, h('span', null, '发表年份'), yearSelect),
        h('label', { class: 'lp-field' }, h('span', null, '流程'), stateSelect),
        h('label', { class: 'lp-field' }, h('span', null, '发表'), pubSelect),
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn',
            onclick: () => {
              resetFilters();
              render();
            },
          },
          '清空筛选',
        ),
      ),
    );
  }

  function filteredPapers() {
    const q = state.search.trim().toLowerCase();
    return state.papers.filter((p) => {
      const y = publicationYear(p);
      if (state.year && y !== state.year) return false;
      if (state.workflow && p.state !== state.workflow) return false;
      if (state.publication && p.publicationStatus !== state.publication) return false;
      if (q && !(String(p.title || '') + ' ' + String(p.authors || '')).toLowerCase().includes(q)) return false;
      return true;
    });
  }

  function emptyLibrary() {
    const [title, note] = roleGuidance();
    return h(
      'section',
      { class: 'lp-no-items' },
      h('div', { class: 'lp-paper-icon', 'aria-hidden': 'true' }),
      h('h2', null, title),
      h('p', null, note),
    );
  }

  function listBodyNode() {
    const papers = filteredPapers();
    if (!papers.length)
      return h(
        'div',
        { class: 'lp-no-match' },
        '没有符合条件的论文',
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn',
            onclick: () => {
              resetFilters();
              render();
            },
          },
          '查看全部',
        ),
      );
    return h(
      'ul',
      { class: 'lp-list' },
      papers.map((p) =>
        h(
          'li',
          null,
          state.capabilities.export
            ? h('input', {
                type: 'checkbox',
                'aria-label': '选择 ' + (p.title || '论文'),
                id: 'lp-select-' + p.id,
                checked: state.selected.has(p.id),
                onchange: (e) => toggleSelection(p, e.target.checked),
              })
            : null,
          h(
            'button',
            {
              type: 'button',
              class: 'lp-item' + (state.detail && state.detail.id === p.id ? ' lp-item-active' : ''),
              onclick: () => selectPaper(p.id),
            },
            h('span', { class: 'lp-item-title' }, p.title || '未命名论文'),
            h(
              'span',
              { class: 'lp-item-meta' },
              [
                personText(p.owner, ''),
                publicationYear(p),
                WORKFLOW[p.state] || p.state,
              ]
                .filter(Boolean)
                .join(' · '),
            ),
            h(
              'span',
              { class: 'lp-item-flags' },
              [
                p.number || '',
                p.publicationStatus ? PUBLICATION[p.publicationStatus] || p.publicationStatus : '',
              ]
                .filter(Boolean)
                .join(' · '),
            ),
          ),
        ),
      ),
    );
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

  function detailNode() {
    if (!state.detail) return null;
    const p = state.detail;
    const advisor = p.advisor || {};
    const actions = Array.isArray(p.actions) ? p.actions : [];
    const actionNames = actions.map((a) => (typeof a === 'string' ? a : a.name));
    const actionButton = (name, text, primary) => {
      if (!actionNames.includes(name)) return null;
      return h(
        'button',
        {
          type: 'button',
          class: 'lp-btn' + (primary ? ' lp-btn-primary' : ''),
          onclick: () => runAction(name),
        },
        text,
      );
    };
    const history = Array.isArray(p.history) ? p.history : [];
    const missing = Array.isArray(p.missingReasons) ? p.missingReasons : [];
    const returnInfo = latestReturnInfo(p);
    const editableNow = canWrite(p);
    const reviewMode = actionNames.includes('return') || actionNames.includes('approve');
    const ownerReview = p.state === 'review' && actionNames.includes('withdraw');
    const archived = p.state === 'archived';
    const fileNode = filesSection(p, false, { title: editableNow ? '论文材料' : null, readonlyMessage: null });
    const actionBar = h(
      'div',
      { class: 'lp-actions' },
      editableNow && p.state === 'draft'
        ? h(
            'button',
            { type: 'button', class: 'lp-btn lp-btn-primary', onclick: () => openWizard(p, 1) },
            '继续编辑并提交',
          )
        : null,
      editableNow && p.state === 'returned'
        ? h('button', { type: 'button', class: 'lp-btn', onclick: () => openWizard(p, 1) }, '编辑基本信息')
        : null,
      archived ? actionButton('revise', '创建新版本', true) : null,
      editableNow || archived ? null : actionButton('revise', p.revisionPending ? '继续创建新版本' : '修订为新版本'),
      actionButton('return', '退回意见'),
      actionButton('approve', p.state === 'failed' ? '重试归档' : '确认通过', true),
      actionButton('withdraw', '撤回并编辑', true),
      actionButton('reassign', '改派导师'),
      state.capabilities.export
        ? h(
            'a',
            {
              class: 'lp-btn',
              href: apiBase + '/export?paperId=' + encodeURIComponent(p.id),
              target: '_blank',
              rel: 'noopener',
            },
            '单篇资料包',
          )
        : null,
    );
    const returnAlert = returnInfo
      ? h(
          'section',
          { class: 'lp-return', role: 'alert' },
          h('h3', null, p.revisionPending ? '原版本已保存，请继续创建新版本' : '导师退回，请补交后再提交'),
          h(
            'p',
            { class: 'lp-meta' },
            '退回人：' +
              returnInfo.actor +
              ' · ' +
              returnInfo.at +
              (returnInfo.version ? ' · 版本 ' + returnInfo.version : ''),
          ),
          h('p', { class: 'lp-return-reason' }, returnInfo.reason),
          actionNames.includes('submit')
            ? h(
                'div',
                { class: 'lp-return-actions' },
                h(
                  'button',
                  { type: 'button', class: 'lp-btn lp-btn-primary', onclick: () => openWizard(p, 2) },
                  '补交并重新提交',
                ),
              )
            : null,
        )
      : null;
    const historyNode = history.length
      ? h(
          'ol',
          { class: 'lp-history' },
          history.map((item) => {
            const reason = item.reason ? ' · 意见：' + item.reason : '';
            return h(
              'li',
              { class: item.action === 'return' ? 'lp-history-return' : '' },
              [
                formatTime(item.at),
                personText(item.actor),
                actionText(item.action),
                item.version ? '版本 ' + item.version : '',
                reason,
              ]
                .filter(Boolean)
                .join(' · '),
            );
          }),
        )
      : h('p', { class: 'lp-empty' }, '暂无历史记录。');
    return h(
      'article',
      { class: 'lp-detail', 'aria-label': '论文详情' },
      h('button', { type: 'button', class: 'lp-back', onclick: closeDetail }, '返回论文列表'),
      h(
        'div',
        { class: 'lp-detail-head' },
        h(
          'div',
          null,
          h('h2', { tabindex: '-1' }, p.title || '未命名论文'),
          h(
            'p',
            { class: 'lp-meta' },
            [
              '提交人 ' + personText(p.owner, '账号不可用'),
              '导师 ' + personText(advisor, '待确认'),
              p.number || '',
              p.version ? '版本 ' + p.version : '',
            ]
              .filter(Boolean)
              .join(' · '),
          ),
        ),
        statusLine(p),
      ),
      returnAlert,
      !reviewMode && actionBar.childElementCount ? actionBar : null,
      ownerReview ? h('p', { class: 'lp-readonly' }, '审核通过前可撤回，已上传的材料会保留。') : null,
      archived && actionNames.includes('revise')
        ? h('p', { class: 'lp-readonly' }, '已归档的版本只读。补充材料请创建新版本。')
        : null,
      p.state === 'queued' ? h('p', { class: 'lp-readonly' }, '导师已通过，正在等待归档。') : null,
      missing.length
        ? h(
            'div',
            { class: 'lp-missing', role: 'status' },
            h('strong', null, '缺项说明'),
            h('span', null, missing.join('、')),
          )
        : null,
      reviewMode ? fileNode : null,
      reviewMode ? actionBar : null,
      h(
        'dl',
        { class: 'lp-meta-grid' },
        h('div', null, h('dt', null, '作者'), h('dd', null, authorsText(p.authors))),
        h(
          'div',
          null,
          h('dt', null, '发表'),
          h(
            'dd',
            null,
            (PUBLICATION[p.publicationStatus] || p.publicationStatus || '—') +
              (p.publishedAt ? ' · ' + p.publishedAt : ''),
          ),
        ),
        h('div', null, h('dt', null, '刊物/会议'), h('dd', null, p.venue || '—')),
        h('div', null, h('dt', null, 'DOI'), h('dd', null, p.doi || '—')),
        h('div', null, h('dt', null, '项目编号'), h('dd', null, p.project || '—')),
        h('div', null, h('dt', null, '备注'), h('dd', null, p.notes || '—')),
        archived
          ? h('div', null, h('dt', null, '备份状态'), h('dd', null, label(p.backupStatus, BACKUP)))
          : null,
      ),
      !reviewMode ? fileNode : null,
      p.reviewIssue ? h('div', { class: 'lp-banner lp-banner-error' }, p.reviewIssue) : null,
      p.receiptStatus === 'invalid'
        ? h('div', { class: 'lp-banner lp-banner-error' }, '归档回执与送审记录不一致，请联系管理员核对。')
        : null,
      p.archiveFailure
        ? h(
            'div',
            { class: 'lp-banner lp-banner-error' },
            '归档失败：' + (p.archiveFailure.reason || '原因未记录') + ' · ' + formatTime(p.archiveFailure.at),
          )
        : null,
      h(
        'section',
        { class: 'lp-section' },
        h('h3', null, '审核与版本历史'),
        historyNode,
        p.versionDiff || p.diff
          ? h(
              'div',
              { class: 'lp-diff' },
              h('h4', null, '版本差异'),
              h(
                'pre',
                null,
                typeof (p.versionDiff || p.diff) === 'string'
                  ? p.versionDiff || p.diff
                  : JSON.stringify(p.versionDiff || p.diff, null, 2),
              ),
            )
          : null,
      ),
    );
  }

  return { detailNode, emptyLibrary, filteredPapers, listNode, renderHeader, resetFilters, scopeTabs };
}
