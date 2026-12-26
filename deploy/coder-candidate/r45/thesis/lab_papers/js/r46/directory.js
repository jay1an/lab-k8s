export function createDirectory(
  { api, render, setError, state },
  { h, isAmbiguousPerson, personOptionLabel, personText },
  { closeDialog, openDialog },
) {
  function advisorChoices(currentUid) {
    const map = new Map();
    const add = (a) => {
      if (a && a.uid) map.set(a.uid, a);
    };
    (state.advisors || []).forEach(add);
    (state.people || []).forEach((row) => {
      if (row.teacher || row.student === false) add(row);
      (row.advisors || []).forEach(add);
    });
    if (currentUid && !map.has(currentUid))
      map.set(currentUid, { uid: currentUid, name: '当前导师（姓名待确认）', login: currentUid });
    return Array.from(map.values());
  }

  async function loadPeople(append) {
    const request = ++state.peopleSequence;
    state.loading = true;
    render();
    try {
      const params = ['limit=50'];
      if (state.directoryQuery) params.push('query=' + encodeURIComponent(state.directoryQuery));
      if (append && state.peopleNext) params.push('cursor=' + encodeURIComponent(state.peopleNext));
      const data = await api('/directory?' + params.join('&'));
      if (request !== state.peopleSequence) return;
      const items = Array.isArray(data.items) ? data.items : Array.isArray(data) ? data : [];
      state.people = append ? state.people.concat(items) : items;
      state.peopleTotal = Number(data.total || state.people.length);
      state.peopleNext = data.nextCursor || null;
      state.error = '';
    } catch (e) {
      if (request === state.peopleSequence) {
        state.error = e.message;
        state.people = [];
        state.peopleNext = null;
      }
    } finally {
      if (request === state.peopleSequence) {
        state.loading = false;
        render();
      }
    }
  }

  function peopleNode() {
    const search = h(
      'div',
      { class: 'lp-filters' },
      h(
        'label',
        { class: 'lp-field lp-field-inline' },
        h('span', null, '搜索姓名或登录名'),
        h('input', {
          type: 'search',
          value: state.directoryQuery,
          onkeydown: (e) => {
            if (e.key === 'Enter') {
              state.directoryQuery = e.target.value;
              loadPeople();
            }
          },
          onchange: (e) => {
            state.directoryQuery = e.target.value;
            loadPeople();
          },
        }),
      ),
      h('button', { type: 'button', class: 'lp-btn', onclick: () => loadPeople() }, '筛选'),
      h('span', { class: 'lp-count' }, '共 ' + (state.peopleTotal || state.people.length) + ' 个账号'),
    );
    if (!state.people.length)
      return h('div', null, search, h('p', { class: 'lp-empty' }, '没有符合条件的账号。'));
    const rows = state.people.map((row) =>
      h(
        'tr',
        null,
        h('td', null, personText(row, '姓名待补')),
        h('td', null, (row.advisors || []).map((a) => personText(a, '姓名待补')).join('、') || '未指定'),
        h(
          'td',
          null,
          h(
            'button',
            { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => reassignPerson(row) },
            '改派',
          ),
        ),
      ),
    );
    const thead = h(
      'thead',
      null,
      h('tr', null, h('th', null, '学生'), h('th', null, '导师'), h('th', null, '操作')),
    );
    return h(
      'div',
      null,
      search,
      h('table', { class: 'lp-table' }, thead, h('tbody', null, rows)),
      state.peopleNext
        ? h('button', { type: 'button', class: 'lp-btn', onclick: () => loadPeople(true) }, '加载更多')
        : null,
    );
  }

  function reassignPerson(row) {
    const options = advisorChoices((row.advisors && row.advisors[0] && row.advisors[0].uid) || '');
    const selected = new Set((row.advisors || []).map((a) => a.uid));
    const ambiguous = options.filter((a) => isAmbiguousPerson(a, options));
    const selectedAmbiguous = ambiguous.filter((a) => selected.has(a.uid));
    if (selectedAmbiguous.length) {
      openDialog(
        '编辑导师关系',
        h(
          'div',
          { class: 'lp-form' },
          h(
            'div',
            { class: 'lp-banner lp-banner-warn' },
            '当前绑定导师中有姓名相同的账号，现有资料无法仅凭姓名区分。为避免改错或静默解绑，本页不提供盲选；请在可信账号目录核实身份后再维护。',
          ),
          h('p', { class: 'lp-meta' }, '当前有 ' + selectedAmbiguous.length + ' 位同名导师需要核实。'),
        ),
      );
      return;
    }
    const visible = options.filter((a) => !isAmbiguousPerson(a, options));
    const form = h(
      'form',
      {
        class: 'lp-form',
        onsubmit: async (e) => {
          e.preventDefault();
          const d = new FormData(e.target);
          const select = e.target.querySelector('select[name=advisorUids]');
          const advisorUids = Array.from(select.selectedOptions).map((o) => o.value);
          const reason = String(d.get('reason') || '').trim();
          if (!advisorUids.length) {
            setError('至少保留一位导师');
            return;
          }
          if (!reason) return;
          try {
            await api('/assign', { method: 'POST', body: { studentUid: row.uid, advisorUids, reason } });
            closeDialog();
            await loadPeople();
          } catch (err) {
            closeDialog();
            setError(err.message);
          }
        },
      },
      ambiguous.length
        ? h(
            'div',
            { class: 'lp-banner lp-banner-warn' },
            '有 ' +
              ambiguous.length +
              ' 位导师姓名相同，现有资料无法仅凭姓名区分；已隐藏同名选项。请先在可信账号目录核实身份，避免盲选。',
          )
        : null,
      h(
        'label',
        null,
        '导师集合（保留已绑定；可多选；不会静默覆盖） *',
        h(
          'select',
          { name: 'advisorUids', multiple: true, size: '5', required: true },
          visible.map((a) => {
            const o = h('option', { value: a.uid }, personOptionLabel(a, options));
            o.selected = selected.has(a.uid);
            return o;
          }),
        ),
      ),
      h('label', null, '变更原因 *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h(
        'div',
        { class: 'lp-dialog-actions' },
        h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'),
        h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '保存导师关系'),
      ),
    );
    openDialog('编辑导师关系', form);
  }

  return { loadPeople, peopleNode };
}
