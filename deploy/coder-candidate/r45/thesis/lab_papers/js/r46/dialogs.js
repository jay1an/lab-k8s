export function createDialogs({ root, state, refresh }, { h }, { renderWizard, resume }) {
  function ensureDialogHost() {
    let host = document.getElementById('lab-papers-dialog-host');
    if (host) return host;
    host = document.createElement('div');
    host.id = 'lab-papers-dialog-host';
    host.className = 'lp-dialog-host';
    (root.parentElement || document.body).appendChild(host);
    return host;
  }

  function openDialog(title, content, opts) {
    const options = opts || {};
    const host = ensureDialogHost();
    if (!state.wizard && !state.dialogKind) state.dialogReturnFocus = document.activeElement;
    const dialog = h(
      'dialog',
      {
        id: 'lab-papers-dialog',
        'aria-labelledby': 'lp-dialog-title',
        class: 'lp-dialog' + (options.class ? ' ' + options.class : ''),
      },
      h(
        'div',
        { class: 'lp-dialog-head' },
        h('h2', { id: 'lp-dialog-title' }, title),
        h(
          'button',
          { type: 'button', class: 'lp-dialog-close', 'aria-label': '关闭', onclick: () => closeDialog() },
          '×',
        ),
      ),
      h('div', { class: 'lp-dialog-body' }, content),
      options.footer ? h('div', { class: 'lp-dialog-footer' }, options.footer) : null,
    );
    dialog.addEventListener('cancel', (e) => {
      e.preventDefault();
      closeDialog();
    });
    host.replaceChildren(dialog);
    state.dialogKind = options.wizard ? 'wizard' : 'generic';
    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute('open', '');
    const focusTarget =
      dialog.querySelector(
        '.lp-dialog-body :is(input:not([type=hidden]), textarea, select, button):enabled',
      ) || dialog.querySelector('.lp-dialog-close');
    if (focusTarget) focusTarget.focus();
    return dialog;
  }

  function closeDialog(requested) {
    // A click listener also receives an argument. Only our explicit true can
    // dismiss a pending write or discard a dirty wizard without prompting.
    const force = requested === true;
    const dialog = document.getElementById('lab-papers-dialog');
    const kind = state.dialogKind;
    if (!force && dialog?.getAttribute('aria-busy') === 'true') return false;
    const reason = dialog?.querySelector('.lp-decision textarea[name="reason"]');
    const unconfirmed = !force && (dialog?.hasAttribute('data-unconfirmed') || state.wizard?.checkSubmission);
    if (unconfirmed) {
      if (!window.confirm('还无法确认提交结果。关闭后将重新读取列表，未提交的文字不会保留。确定关闭？'))
        return false;
    } else if (!force && reason instanceof HTMLTextAreaElement && reason.value.trim()) {
      if (!window.confirm('关闭后不会保留本次输入的意见，确定关闭？')) return false;
    }
    if (kind === 'wizard' && state.wizard && state.wizard.busy && !force) return false;
    if (kind === 'wizard' && !force && state.wizard && state.wizard.dirty) {
      if (!window.confirm('还有未保存的内容，确定关闭？草稿中已保存的材料不会丢失。')) return false;
    }
    if (dialog) dialog.remove();
    state.dialogKind = null;
    if (kind === 'wizard') {
      state.wizard = null;
      if (state.dialogReturnFocus && typeof state.dialogReturnFocus.focus === 'function')
        state.dialogReturnFocus.focus();
      state.dialogReturnFocus = null;
    } else if (state.wizard) {
      state.dialogKind = 'wizard';
      showWizardDialog();
    } else if (state.dialogReturnFocus && typeof state.dialogReturnFocus.focus === 'function') {
      state.dialogReturnFocus.focus();
      state.dialogReturnFocus = null;
    }
    if (unconfirmed) {
      state.detail = null;
      refresh();
    }
    resume();
    return true;
  }

  function showWizardDialog() {
    if (!state.wizard) return;
    const host = ensureDialogHost();
    if (!state.dialogReturnFocus) state.dialogReturnFocus = document.activeElement;
    const dialog = h(
      'dialog',
      { id: 'lab-papers-dialog', 'aria-labelledby': 'lp-dialog-title', class: 'lp-dialog lp-wizard' },
      h(
        'div',
        { class: 'lp-dialog-head' },
        h('h2', { id: 'lp-dialog-title' }, '新建论文'),
        h(
          'button',
          { type: 'button', class: 'lp-dialog-close', 'aria-label': '关闭', onclick: () => closeDialog() },
          '×',
        ),
      ),
      h('div', { class: 'lp-dialog-body', id: 'lp-wizard-body' }),
      h('div', { class: 'lp-dialog-footer', id: 'lp-wizard-footer' }),
    );
    dialog.addEventListener('cancel', (e) => {
      e.preventDefault();
      closeDialog();
    });
    host.replaceChildren(dialog);
    state.dialogKind = 'wizard';
    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute('open', '');
    renderWizard();
    const first = dialog.querySelector('textarea, input:not([type=hidden]), select');
    if (first) first.focus();
  }

  return { closeDialog, openDialog, showWizardDialog };
}
