export function createReview(
  { h, isAmbiguousPerson, personOptionLabel, personText },
  { api, refresh, setError, state },
  { closeDialog, openDialog },
  { openWizard },
  { loadPeople },
  { submitBlocker },
) {
  function withdrawDialog(p) {
    const form = h(
      'form',
      {
        class: 'lp-form',
        onsubmit: async (e) => {
          e.preventDefault();
          const submit = e.target.querySelector('button[type=submit]');
          if (submit) {
            submit.disabled = true;
            submit.textContent = '撤回中…';
          }
          try {
            const latest = await api('/papers/' + p.id + '/withdraw', {
              method: 'POST',
              body: { revision: p.revision },
            });
            closeDialog();
            state.detail = latest;
            await refresh();
            openWizard(state.detail, 1);
          } catch (err) {
            closeDialog();
            if (err.status === 409) {
              await refresh();
              setError(
                '撤回未完成：论文的状态或修订已变化，已重新读取。请核对最新内容后再决定是否撤回，系统不会自动撤回或送审。',
              );
            } else {
              setError('撤回失败：' + err.message);
            }
          }
        },
      },
      h(
        'p',
        { class: 'lp-meta' },
        '论文将移出导师待审核列表，回到草稿。版本和附件都会保留，修改后请重新送审。',
      ),
      h(
        'p',
        { class: 'lp-meta' },
        '当前论文：' + personText(p.title, '未命名论文') + ' · 版本 ' + (p.version || 1),
      ),
      h(
        'div',
        { class: 'lp-dialog-actions' },
        h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '暂不撤回'),
        h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认撤回并编辑'),
      ),
    );
    openDialog('撤回并编辑', form);
  }

  function reasonDialog(title, labelText, onSubmit, required) {
    const must = required !== false;
    const form = h(
      'form',
      {
        class: 'lp-form',
        onsubmit: (e) => {
          e.preventDefault();
          const reason = String(new FormData(e.target).get('reason') || '').trim();
          if (must && !reason) return;
          onSubmit(reason);
        },
      },
      h(
        'label',
        null,
        labelText + (must ? ' *' : '（可选）'),
        h('textarea', { name: 'reason', rows: '3', required: must }),
      ),
      h(
        'div',
        { class: 'lp-dialog-actions' },
        h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'),
        h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认'),
      ),
    );
    openDialog(title, form);
  }

  async function runAction(name) {
    const p = state.detail;
    if (!p) return;
    if (name === 'withdraw') {
      withdrawDialog(p);
      return;
    }
    if (name === 'reassign') {
      if (state.capabilities.directory && !state.people.length) await loadPeople();
      await reassignDialog(p);
      return;
    }
    if (name === 'submit') {
      const blocker = submitBlocker(p);
      if (blocker) {
        setError(blocker);
        return;
      }
    }
    if (name === 'return' || name === 'revise') {
      const isRevise = name === 'revise';
      reasonDialog(
        isRevise ? (p.state === 'archived' ? '为已归档论文创建新版本' : '修订论文') : '退回论文',
        isRevise ? '新版本说明' : '退回原因',
        async (reason) => {
          try {
            await api('/papers/' + p.id + '/' + name, {
              method: 'POST',
              body: { revision: p.revision, reason },
            });
            closeDialog();
            await refresh();
          } catch (e) {
            closeDialog();
            setError(e.message);
          }
        },
        !isRevise,
      );
      return;
    }
    try {
      if (name === 'save' || name === 'submit') {
        setError('请使用三步提交窗口编辑和送审。');
        return;
      }
      await api('/papers/' + p.id + '/' + name, { method: 'POST', body: { revision: p.revision } });
      await refresh();
    } catch (e) {
      setError(e.message);
    }
  }

  async function reassignDialog(p) {
    let options = Array.isArray(p.advisors) ? p.advisors : [];
    if (!options.length) {
      const row = (state.people || []).find((x) => x.uid === (p.owner && p.owner.uid));
      if (row && Array.isArray(row.advisors)) options = row.advisors;
    }
    if (!options.length && p.advisor && p.advisor.uid) options = [p.advisor];
    if (!options.length) {
      setError('该学生当前没有已绑定导师，无法改派');
      return;
    }
    const ambiguous = options.filter((a) => isAmbiguousPerson(a, options));
    if (p.advisor && isAmbiguousPerson(p.advisor, options)) {
      openDialog(
        '改派导师',
        h(
          'div',
          { class: 'lp-form' },
          h(
            'div',
            { class: 'lp-banner lp-banner-warn' },
            '当前导师姓名与其他候选相同，现有资料无法仅凭姓名区分。为避免改错，请在可信账号目录核实身份并先维护师生关系；本页不提供盲选。',
          ),
          h(
            'p',
            { class: 'lp-meta' },
            '当前绑定保持为：' + personOptionLabel(p.advisor, options) + '（如需更换请先由管理员核实）',
          ),
        ),
      );
      return;
    }
    const visible = options.filter((a) => !isAmbiguousPerson(a, options));
    if (!visible.length) {
      setError('当前导师姓名无法区分，请管理员核实账号后先维护师生关系');
      return;
    }
    const form = h(
      'form',
      {
        class: 'lp-form',
        onsubmit: async (e) => {
          e.preventDefault();
          const d = new FormData(e.target);
          const advisorUid = String(d.get('advisorUid') || '');
          const reason = String(d.get('reason') || '').trim();
          if (!advisorUid || !reason) return;
          try {
            await api('/papers/' + p.id + '/reassign', {
              method: 'POST',
              body: { revision: p.revision, advisorUid, reason },
            });
            closeDialog();
            await refresh();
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
        '当前绑定导师（仅可改派给该学生已绑定导师）*',
        h(
          'select',
          { name: 'advisorUid', required: true },
          visible.map((a) => {
            const o = h('option', { value: a.uid }, personOptionLabel(a, options));
            if (p.advisor && a.uid === p.advisor.uid) o.selected = true;
            return o;
          }),
        ),
      ),
      h('label', null, '改派原因 *', h('textarea', { name: 'reason', rows: '3', required: true })),
      h(
        'div',
        { class: 'lp-dialog-actions' },
        h('button', { type: 'button', class: 'lp-btn', onclick: closeDialog }, '取消'),
        h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, '确认改派'),
      ),
    );
    openDialog('改派导师', form);
  }

  return { runAction };
}
