export function createEditor(
  { state, captureFocus, reminder, restoreFocus },
  { hydrateUploads, pendingUploads },
  {
    nameProblem,
    nextBasic,
    nextMaterials,
    readMaterialsFields,
    saveDraftNow,
    submitWizard,
    wizardFields,
    wizardUploadInfo,
  },
  { PUBLICATION, TEMPLATE_FOLDERS, h, isAmbiguousPerson, personOptionLabel, personText },
  { closeDialog, showWizardDialog },
  { wizardMaterialsNode, wizardConfirmNode },
) {
  function wizardAdvisors(p) {
    const map = new Map();
    const add = (a) => {
      if (a && a.uid) map.set(a.uid, a);
    };
    (state.advisors || []).forEach(add);
    if (p?.advisor?.uid && !map.has(p.advisor.uid)) add(p.advisor);
    return Array.from(map.values());
  }

  function openWizard(paper, step) {
    const existing = Boolean(paper);
    if (existing) {
      state.detail = paper;
      hydrateUploads(paper);
    }
    const fields = wizardFields(paper);
    state.wizard = {
      paperId: paper ? paper.id : null,
      revision: paper ? paper.revision : 0,
      version: paper ? paper.version || 1 : 1,
      ownCount: 0,
      ownInFlight: 0,
      reconcilePromise: null,
      conflict: false,
      step: step || 1,
      data: fields,
      missingData: fields.missingData || '',
      missingCode: fields.missingCode || '',
      otherReasons: fields.otherReasons || [],
      dirty: false,
      busy: false,
      error: '',
      saveState: paper ? 'saved' : 'unsaved',
      saveError: '',
      target: TEMPLATE_FOLDERS[0],
      reasonsOpen: false,
      moreOpen: paper?.state === 'returned',
      fileLimit: 50,
      confirmLimit: 5,
    };
    state.dialogKind = 'wizard';
    showWizardDialog();
  }

  function openCreate() {
    openWizard(null, 1);
  }

  function clearWizardError(w) {
    if (!w || !w.error) return;
    w.error = '';
    const node = document.querySelector('#lab-papers-dialog .lp-wizard-error');
    if (node) node.remove();
    const field = document.querySelector('#lab-papers-dialog [aria-describedby="lp-wizard-error"]');
    if (field) {
      field.removeAttribute('aria-invalid');
      field.removeAttribute('aria-describedby');
    }
  }

  function markWizardDirty(w) {
    if (!w) return;
    w.dirty = true;
    if (w.saveState !== 'failed' && w.saveState !== 'saving') w.saveState = 'unsaved';
    w.saveError = '';
    updateWizardSaveStatus(w);
  }

  function updateWizardInput(w, e) {
    if (e.target && e.target.name) {
      w.data[e.target.name] = e.target.value;
      markWizardDirty(w);
      clearWizardError(w);
    }
  }

  function wizardSteps(step) {
    const labels = ['基本信息', '上传材料', '确认送审'];
    const nodes = [];
    labels.forEach((label, i) => {
      const n = i + 1;
      nodes.push(
        h(
          'li',
          { class: 'lp-step' + (n === step ? ' lp-step-active' : '') + (n < step ? ' lp-step-done' : '') },
          h(
            'span',
            { class: 'lp-step-num' },
            n < step ? h('span', { class: 'lp-step-check', 'aria-label': '已完成' }) : String(n),
          ),
          h('span', null, label),
        ),
      );
      if (i < labels.length - 1)
        nodes.push(
          h('li', { class: 'lp-step-line' + (step > n ? ' lp-step-line-done' : ''), 'aria-hidden': 'true' }),
        );
    });
    return h('ol', { class: 'lp-steps', 'aria-label': '提交步骤' }, nodes);
  }

  function wizardAdvisorNode(w, p) {
    const list = wizardAdvisors(p);
    if (!list.length)
      return h(
        'div',
        { class: 'lp-banner lp-banner-warn' },
        '尚未绑定导师。可先保存草稿，送审前请联系管理员绑定。',
      );
    if (list.length === 1) {
      const a = list[0];
      w.data.advisorUid = a.uid;
      return h(
        'div',
        { class: 'lp-advisor-single' },
        h('span', { class: 'lp-avatar' }, personText(a, '?').slice(0, 1)),
        h('span', null, personOptionLabel(a, list)),
      );
    }
    const current = list.find((a) => a.uid === w.data.advisorUid) || null;
    const unique = list.filter((a) => !isAmbiguousPerson(a, list));
    const ambiguous = list.filter((a) => isAmbiguousPerson(a, list));
    const warning = ambiguous.length
      ? h(
          'div',
          { class: 'lp-banner lp-banner-warn' },
          '有 ' +
            ambiguous.length +
            ' 位导师姓名相同，现有可信资料无法仅凭姓名区分；已隐藏这些选项，避免盲选。请联系管理员在“师生管理”核实账号并改派后再选择。',
        )
      : null;
    if (current && isAmbiguousPerson(current, list)) {
      return h(
        'div',
        { class: 'lp-advisor-block' },
        warning,
        h(
          'div',
          { class: 'lp-advisor-single' },
          h('span', { class: 'lp-avatar' }, personText(current, '?').slice(0, 1)),
          h('span', null, personOptionLabel(current, list) + '（保持当前绑定；如需更换请联系管理员）'),
        ),
      );
    }
    if (!unique.length)
      return h(
        'div',
        { class: 'lp-advisor-block' },
        warning,
        h('p', { class: 'lp-meta' }, '可先保存草稿，正式送审前必须由管理员完成可核实的导师绑定。'),
      );
    return h(
      'div',
      { class: 'lp-advisor-block' },
      warning,
      h(
        'select',
        {
          name: 'advisorUid',
          onchange: (e) => {
            updateWizardInput(w, e);
            renderWizard();
          },
        },
        h('option', { value: '' }, '请选择导师'),
        unique.map((a) => {
          const o = h('option', { value: a.uid }, personOptionLabel(a, list));
          o.selected = w.data.advisorUid === a.uid;
          return o;
        }),
      ),
    );
  }

  function wizardBasicNode(w, p) {
    const statusOptions = Object.entries(PUBLICATION);
    const pub = h(
      'select',
      {
        name: 'publicationStatus',
        onchange: (e) => {
          updateWizardInput(w, e);
          renderWizard();
        },
      },
      statusOptions.map(([v, t]) => {
        const o = h('option', { value: v }, t);
        o.selected = w.data.publicationStatus === v;
        return o;
      }),
    );
    const field = (labelText, name) =>
      h(
        'label',
        null,
        labelText,
        h('input', {
          name,
          value: w.data[name] || '',
          oninput: (e) => updateWizardInput(w, e),
        }),
      );
    const published = w.data.publicationStatus === 'published';
    const returned = p?.state === 'returned';
    const notes = h(
      'label',
      null,
      '备注',
      h(
        'textarea',
        { name: 'notes', rows: '3', oninput: (e) => updateWizardInput(w, e) },
        w.data.notes || '',
      ),
    );
    return h(
      'form',
      {
        id: 'lp-wizard-form',
        class: 'lp-form',
        inert: w.busy ? '' : null,
        onsubmit: (e) => {
          e.preventDefault();
          nextBasic();
        },
      },
      returned ? notes : null,
      h(
        'label',
        null,
        '论文标题 *',
        h(
          'textarea',
          { name: 'title', rows: '2', required: true, oninput: (e) => updateWizardInput(w, e) },
          w.data.title || '',
        ),
      ),
      h(
        'label',
        null,
        '全部作者（按署名顺序） *',
        h('input', {
          name: 'authors',
          required: true,
          value: w.data.authors || '',
          oninput: (e) => updateWizardInput(w, e),
        }),
      ),
      h('p', { class: 'lp-meta' }, '多位作者用逗号分隔。'),
      h(
        'div',
        { class: 'lp-form-row' },
        h('label', null, '发表状态 *', pub),
        h('label', null, '审核导师', wizardAdvisorNode(w, p)),
      ),
      published
        ? h(
            'label',
            null,
            '发表日期 *',
            h('input', {
              name: 'publishedAt',
              type: 'date',
              value: w.data.publishedAt || '',
              required: true,
              oninput: (e) => updateWizardInput(w, e),
            }),
          )
        : null,
      h(
        'details',
        {
          class: 'lp-more',
          open: w.moreOpen,
          ontoggle: (event) => {
            if (event.target.isConnected) w.moreOpen = event.target.open;
          },
        },
        h('summary', null, '补充信息'),
        h(
          'div',
          { class: 'lp-more-body' },
          field('刊物/会议', 'venue'),
          field('DOI', 'doi'),
          field('项目编号', 'project'),
          returned ? null : notes,
        ),
      ),
    );
  }

  function wizardErrorNode(w) {
    if (w.conflict) {
      return h(
        'div',
        { class: 'lp-banner lp-banner-error lp-conflict', role: 'alert' },
        h('strong', null, '当前编辑或核对已失效'),
        h(
          'p',
          null,
          '论文已被其他页面、附件操作或改派更新；你正在看的是修订 ' +
            w.conflict.revision +
            '，正式送审绑定的是该修订。为避免送出未经核对的内容，系统没有自动刷新、覆盖或重试。',
        ),
        h(
          'p',
          { class: 'lp-meta' },
          '请重新加载页面，核对最新标题、导师、附件和修订后再继续。当前输入不会自动提交，草稿中已保存的材料不会丢失。',
        ),
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn lp-btn-small',
            onclick: () => {
              window.location.reload();
            },
          },
          '重新加载页面',
        ),
      );
    }
    return w.error
      ? h(
          'div',
          { id: 'lp-wizard-error', class: 'lp-banner lp-banner-error lp-wizard-error', role: 'alert' },
          w.error,
        )
      : null;
  }

  function wizardFooter(w, note, buttons) {
    return [
      h('div', { class: 'lp-dialog-footer-note' }, note),
      h('div', { class: 'lp-dialog-actions', 'data-step': w.step }, buttons),
    ];
  }

  function wizardSavePresentation(w, p) {
    const uploads = wizardUploadInfo(p);
    let state = w.saveState || 'unsaved';
    if (w.conflict) return { state: 'failed', label: '需重新核对（未保存/未提交）' };
    if (w.dirty && state === 'saved') state = 'unsaved';
    let label =
      state === 'saving'
        ? '保存中…'
        : state === 'saved'
          ? '已保存'
          : state === 'failed'
            ? '保存失败'
            : w.paperId
              ? '有未保存修改'
              : '未保存';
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
    return h(
      'p',
      {
        class: 'lp-save-status lp-save-' + status.state,
        'data-state': status.state,
        role: 'status',
        'aria-live': 'polite',
      },
      h('strong', null, status.label),
      p
        ? h(
            'span',
            { class: 'lp-save-version' },
            '版本 ' + (p.version || 1) + (w.step === 3 ? ' · 修订 ' + w.revision : ''),
          )
        : null,
    );
  }

  function updateWizardSaveStatus(w) {
    if (!w || state.wizard !== w || state.dialogKind !== 'wizard') return;
    const dialog = document.getElementById('lab-papers-dialog');
    if (!dialog) return;
    const current = dialog.querySelector('.lp-save-status');
    if (!current) return;
    const p = w.paperId && state.detail && state.detail.id === w.paperId ? state.detail : null;
    current.replaceWith(wizardSaveStatusNode(w, p));
  }

  function renderWizard() {
    const w = state.wizard;
    if (!w) return;
    const dialog = document.getElementById('lab-papers-dialog');
    if (!dialog || state.dialogKind !== 'wizard') return;
    const title =
      w.step === 3 ? '确认送审' : w.step === 2 ? '上传论文材料' : w.paperId ? '编辑论文' : '新建论文';
    const heading = dialog.querySelector('.lp-dialog-head h2');
    if (heading) heading.textContent = title;
    const body = dialog.querySelector('.lp-dialog-body');
    const footer = dialog.querySelector('.lp-dialog-footer');
    if (!(body instanceof HTMLElement) || !footer) return;
    const stepChanged = w.renderedStep !== w.step;
    const cursor = stepChanged || w.busy ? null : captureFocus(body);
    const previousScroll = stepChanged ? 0 : body.scrollTop;
    w.renderedStep = w.step;
    const close = dialog.querySelector('.lp-dialog-close');
    if (close instanceof HTMLButtonElement) close.disabled = Boolean(w.busy);
    body.inert = Boolean(w.busy);
    const statusPaper = w.paperId && state.detail && state.detail.id === w.paperId ? state.detail : null;
    const returned = statusPaper?.state === 'returned';
    const saveLabel = returned ? '保存修改' : '保存草稿';
    body.replaceChildren(
      ...[
        wizardSteps(w.step),
        wizardErrorNode(w),
        wizardSaveStatusNode(w, statusPaper),
        returned ? reminder(statusPaper) : null,
      ].filter(Boolean),
    );
    let note = '',
      buttons = [];
    if (w.step === 1) {
      body.append(wizardBasicNode(w, w.paperId ? state.detail : null));
      note = returned ? '保存后仍为待补交，确认送审后导师才能看到修改。' : '下一步会保存草稿。';
      buttons = [
        h(
          'button',
          { type: 'button', class: 'lp-btn', disabled: w.busy, onclick: () => closeDialog() },
          '取消',
        ),
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn',
            disabled: w.busy || Boolean(w.conflict),
            onclick: () => saveDraftNow(false),
          },
          saveLabel,
        ),
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn lp-btn-primary',
            disabled: w.busy || Boolean(w.conflict),
            onclick: nextBasic,
            'aria-label': '下一步，上传材料',
          },
          '下一步',
        ),
      ];
    } else {
      const p = state.detail;
      if (!p) {
        body.append(h('div', { class: 'lp-banner lp-banner-error' }, '草稿尚未创建，请返回第一步。'));
      } else if (w.step === 2) {
        body.append(wizardMaterialsNode(w, p));
        note = returned ? '下一步核对修改，确认后再送审。' : '论文材料不会发布到公共库。';
        const waiting = pendingUploads(p).length > 0;
        buttons = [
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn',
              disabled: w.busy || waiting,
              onclick: () => {
                if (w.busy || pendingUploads(state.detail).length) return;
                readMaterialsFields(w);
                w.step = 1;
                w.error = '';
                renderWizard();
              },
            },
            '上一步',
          ),
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn',
              disabled: w.busy || Boolean(w.conflict) || wizardUploadInfo(p).active.length > 0,
              onclick: () => saveDraftNow(false),
            },
            saveLabel,
          ),
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn lp-btn-primary',
              disabled: w.busy || Boolean(w.conflict),
              onclick: nextMaterials,
              'aria-label': '下一步，核对材料',
            },
            '下一步',
          ),
        ];
      } else {
        const pendingName = nameProblem(p);
        if (pendingName)
          body.append(h('div', { class: 'lp-banner lp-banner-warn', role: 'status' }, pendingName));
        body.append(wizardConfirmNode(w, p, wizardAdvisors(p)));
        note = pendingName
          ? '可先保存，补录姓名后继续。'
          : returned
            ? '保存并退出后仍为待补交。'
            : '审核前可撤回修改，通过后只读。';
        const disabled = w.busy || Boolean(w.conflict);
        buttons = [
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn',
              disabled: w.busy || Boolean(w.checkSubmission),
              onclick: () => {
                if (w.busy || w.checkSubmission) return;
                w.step = 2;
                w.error = '';
                renderWizard();
              },
            },
            '上一步',
          ),
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn',
              disabled: disabled || Boolean(w.checkSubmission),
              onclick: () => saveDraftNow(true),
            },
            '保存并退出',
          ),
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn lp-btn-primary',
              disabled: disabled || Boolean(pendingName),
              onclick: submitWizard,
            },
            w.checkSubmission ? '重新核对' : '提交审核',
          ),
        ];
      }
    }
    footer.replaceChildren(...wizardFooter(w, note, buttons));
    restoreFocus(cursor);
    body.scrollTop = previousScroll;
  }

  return { clearWizardError, markWizardDirty, openCreate, openWizard, renderWizard };
}
