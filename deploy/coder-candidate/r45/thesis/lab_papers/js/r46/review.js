export function createReview(
  { h, isAmbiguousPerson, personOptionLabel, personText },
  { decide, refresh, selectPaper, setError, state },
  { closeDialog, openDialog },
  { openWizard },
  { loadPeople },
) {
  async function completed(p, action, latest) {
    const samePaper = () => state.detail?.id === p.id;
    if (!samePaper()) return refresh();
    const leftReview = state.scope === 'review' && ['return', 'approve'].includes(action);
    if (leftReview) {
      const outcome =
        action === 'return'
          ? '已退回学生补交'
          : latest?.state === 'archived'
            ? '已归档'
            : p.state === 'failed'
              ? '已重新请求归档'
              : latest?.state === 'queued'
                ? '已通过审核，等待归档'
                : '已通过审核';
      state.notice = '《' + p.title + '》' + outcome;
      state.papers = state.papers.filter((row) => row.id !== p.id);
    } else if (action === 'finish') {
      state.notice = '本次送审已结束，论文、附件和审核记录已保留在草稿中。';
    }
    // Never leave an old decision button visible when a follow-up read fails.
    state.detail = leftReview ? null : latest;
    await refresh();
    if (!leftReview && !latest && !state.detail && !state.dialogKind) await selectPaper(p.id, true);
    if (
      action === 'withdraw' &&
      samePaper() &&
      state.detail.state === 'draft' &&
      !state.wizard &&
      !state.dialogKind
    )
      openWizard(state.detail, 1);
  }

  // Keep the original form and the revision the person actually read. While
  // the result is unknown the sole available submit action is a GET.
  function actionDialog(p, action, title, confirm, content, cancel = '取消') {
    const dismiss = h('button', { type: 'button', class: 'lp-btn', onclick: () => closeDialog() }, cancel);
    const submit = h('button', { type: 'submit', class: 'lp-btn lp-btn-primary' }, confirm);
    const message = h('div', { class: 'lp-decision-feedback', role: 'alert' });
    const form = h(
      'form',
      { class: 'lp-form' },
      ...content,
      message,
      h('div', { class: 'lp-dialog-actions' }, dismiss, submit),
    );
    const dialog = openDialog(title, form, { class: 'lp-decision' });
    const reason = form.elements.namedItem('reason');
    let check = null;
    function busy(value) {
      dialog.setAttribute('aria-busy', String(value));
      for (const control of dialog.querySelectorAll('button, select, textarea')) control.disabled = value;
    }

    async function report(error) {
      busy(false);
      check = error.check || null;
      dialog.toggleAttribute('data-unconfirmed', Boolean(check));
      const stale = [401, 403, 404, 409].includes(error.status);
      dismiss.textContent = check || stale ? '关闭窗口' : cancel;
      const hasText = Boolean(reason?.value.trim());
      if (stale && !hasText) {
        closeDialog(true);
        await refresh();
        setError((action === 'withdraw' ? '撤回未完成。' : '') + error.message + ' 请核对当前论文后再操作。');
        return;
      }
      if (reason) reason.readOnly = Boolean(check || stale);
      const advisor = form.elements.namedItem('advisorUid');
      if (advisor) advisor.disabled = Boolean(check || stale);
      submit.disabled = stale;
      submit.textContent = check ? '重新核对' : confirm;
      message.textContent = stale ? '论文状态或权限已变化，请复制意见后关闭并重新核对。' : error.message;
      message.scrollIntoView({ block: 'nearest' });
      if (stale) {
        reason.focus();
        reason.select();
        await refresh();
      } else if (!check && reason) reason.focus({ preventScroll: true });
    }

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submit.disabled || !dialog.isConnected) return;
      const fields = {};
      if (reason) {
        fields.reason = reason.value.trim();
        if (reason.required && !fields.reason) return reason.focus();
      }
      if (action === 'reassign' && !check) {
        fields.advisorUid = String(new FormData(form).get('advisorUid') || '');
        if (!fields.advisorUid) return;
      }
      busy(true);
      message.textContent = '';
      submit.textContent = check ? '核对中…' : action === 'withdraw' ? '撤回中…' : '处理中…';
      let latest;
      try {
        latest = await (check ? check() : decide(p, action, fields));
      } catch (error) {
        if (dialog.isConnected) await report(error);
        return;
      }
      if (!dialog.isConnected) return;
      closeDialog(true);
      await completed(p, action, latest);
    });
  }

  function paperSummary(p) {
    const count = (p.files || []).filter((file) => !file.isDir).length;
    return h(
      'div',
      { class: 'lp-decision-paper' },
      h('strong', null, personText(p.title, '未命名论文')),
      h(
        'p',
        { class: 'lp-meta' },
        '提交人 ' +
          personText(p.owner, '姓名待补') +
          ' · 版本 ' +
          (p.version || 1) +
          ' · ' +
          count +
          ' 个文件',
      ),
    );
  }

  function withdrawDialog(p) {
    actionDialog(
      p,
      'withdraw',
      '撤回并编辑',
      '确认撤回并编辑',
      [
        paperSummary(p),
        h('p', null, '论文将移出导师待审核列表，回到草稿。版本和附件都会保留，修改后请重新送审。'),
      ],
      '暂不撤回',
    );
  }

  function approveDialog(p) {
    const retry = p.state === 'failed';
    actionDialog(
      p,
      'approve',
      retry ? '重新归档这篇论文？' : '通过审核并归档？',
      retry ? '重试归档' : '通过并归档',
      [
        paperSummary(p),
        h(
          'p',
          null,
          retry
            ? '将重新提交当前版本，已审核的材料保持锁定。'
            : '通过后材料将锁定并送交归档，学生不能再撤回或修改。',
        ),
      ],
    );
  }

  function reasonDialog(p, action) {
    const revision = action === 'revise';
    const title = revision ? (p.state === 'archived' ? '为已归档论文创建新版本' : '修订论文') : '退回论文';
    actionDialog(p, action, title, '确认', [
      paperSummary(p),
      h(
        'label',
        null,
        revision ? '新版本说明（可选）' : '退回原因 *',
        h('textarea', { name: 'reason', rows: '3', required: !revision }),
      ),
    ]);
  }

  async function runAction(name) {
    const p = state.detail;
    if (!p || state.dialogKind) return;
    state.notice = '';
    switch (name) {
      case 'approve':
        return approveDialog(p);
      case 'withdraw':
        return withdrawDialog(p);
      case 'finish':
        return actionDialog(
          p,
          'finish',
          '结束本次送审？',
          '确认结束送审',
          [
            paperSummary(p),
            h('p', null, '论文将回到草稿，不再等待补交。附件和审核记录都会保留，之后仍可重新送审。'),
          ],
          '继续补交',
        );
      case 'reassign':
        if (state.capabilities.directory && !state.people.length) await loadPeople();
        if (!state.dialogKind && p.id === state.detail?.id) reassignDialog(p);
        return;
      case 'return':
      case 'revise':
        return reasonDialog(p, name);
    }
  }

  function reassignDialog(p) {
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
    actionDialog(p, 'reassign', '改派导师', '确认改派', [
      paperSummary(p),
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
    ]);
  }

  return { runAction };
}
