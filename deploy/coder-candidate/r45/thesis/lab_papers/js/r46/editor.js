export function createEditor(
  { state, captureFocus, restoreFocus },
  { hydrateUploads, pendingUploads },
  { nextBasic, nextMaterials, readMaterialsFields, saveDraftNow, submitWizard, wizardFields, wizardUploadInfo },
  {
    PUBLICATION,
    TEMPLATE_FOLDERS,
    categoryFiles,
    fileSize,
    h,
    isAmbiguousPerson,
    materialDestination,
    personOptionLabel,
    personText,
  },
  { closeDialog, showWizardDialog },
  { filesSection },
) {
  function wizardAdvisors(p) {
    const map = new Map();
    const add = (a) => {
      if (a && a.uid) map.set(a.uid, a);
    };
    (state.advisors || []).forEach(add);
    if (p && p.advisor && p.advisor.uid) add(p.advisor);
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
    const field = (labelText, name, attrs) =>
      h(
        'label',
        null,
        labelText,
        h('input', {
          name,
          value: w.data[name] || '',
          oninput: (e) => updateWizardInput(w, e),
          ...(attrs || {}),
        }),
      );
    const published = w.data.publicationStatus === 'published';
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
        '全部作者 *',
        h('input', {
          name: 'authors',
          required: true,
          value: w.data.authors || '',
          oninput: (e) => updateWizardInput(w, e),
        }),
      ),
      h('p', { class: 'lp-meta' }, '按署名顺序填写，用逗号分隔。'),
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
        { class: 'lp-more' },
        h('summary', null, '补充信息'),
        h(
          'div',
          { class: 'lp-more-body' },
          field('刊物/会议', 'venue'),
          field('DOI', 'doi'),
          field('项目编号', 'project'),
          field('发表年份', 'year', { type: 'number', min: '1900', max: String(new Date().getFullYear()) }),
          h(
            'label',
            null,
            '备注',
            h(
              'textarea',
              { name: 'notes', rows: '3', oninput: (e) => updateWizardInput(w, e) },
              w.data.notes || '',
            ),
          ),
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
      ? h('div', { class: 'lp-banner lp-banner-error lp-wizard-error', role: 'alert' }, w.error)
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
      p ? h('span', { class: 'lp-save-version' }, '版本 ' + (p.version || 1)) : null,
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
    body.replaceChildren(
      ...[wizardSteps(w.step), wizardErrorNode(w), wizardSaveStatusNode(w, statusPaper)].filter(Boolean),
    );
    let note = '',
      buttons = [];
    if (w.step === 1) {
      body.append(wizardBasicNode(w, w.paperId ? state.detail : null));
      note = '下一步会保存草稿。';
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
          '保存草稿',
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
        note = '论文材料不会发布到公共库。';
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
            '保存草稿',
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
        body.append(wizardConfirmNode(w, p));
        note = '审核前可撤回修改，通过后只读。';
        const disabled = w.busy || Boolean(w.conflict);
        buttons = [
          h(
            'button',
            {
              type: 'button',
              class: 'lp-btn',
              disabled: w.busy,
              onclick: () => {
                if (w.busy) return;
                w.step = 2;
                w.error = '';
                renderWizard();
              },
            },
            '上一步',
          ),
          h(
            'button',
            { type: 'button', class: 'lp-btn', disabled, onclick: () => saveDraftNow(true) },
            '保存并退出',
          ),
          h(
            'button',
            { type: 'button', class: 'lp-btn lp-btn-primary', disabled, onclick: submitWizard },
            '提交审核',
          ),
        ];
      }
    }
    footer.replaceChildren(...wizardFooter(w, note, buttons));
    restoreFocus(cursor);
    body.scrollTop = previousScroll;
  }

  function wizardMaterialsNode(w, p) {
    const dataFiles = categoryFiles(p, '02-原始数据');
    const codeFiles = categoryFiles(p, '04-实验代码');
    const allFiles = (p.files || []).filter((f) => !f.isDir);
    const allBytes = allFiles.reduce((sum, f) => sum + Number(f.size || 0), 0);
    const reasonNode = h(
      'div',
      { class: 'lp-section' },
      h('h4', null, '缺项说明'),
      dataFiles.length
        ? h('p', { class: 'lp-meta' }, '已附原始数据。')
        : h(
            'label',
            { class: 'lp-field' },
            h('span', null, '原始数据缺项说明 *'),
            h(
              'textarea',
              {
                id: 'lp-missing-data',
                rows: '2',
                oninput: (e) => {
                  w.missingData = e.target.value;
                  markWizardDirty(w);
                  clearWizardError(w);
                },
              },
              w.missingData || '',
            ),
          ),
      codeFiles.length
        ? h('p', { class: 'lp-meta' }, '已附实验代码。')
        : h(
            'label',
            { class: 'lp-field' },
            h('span', null, '实验代码缺项说明 *'),
            h(
              'textarea',
              {
                id: 'lp-missing-code',
                rows: '2',
                oninput: (e) => {
                  w.missingCode = e.target.value;
                  markWizardDirty(w);
                  clearWizardError(w);
                },
              },
              w.missingCode || '',
            ),
          ),
      (w.otherReasons || []).length
        ? h(
            'div',
            { class: 'lp-reason-box' },
            h('strong', null, '既有其他说明（保留）'),
            h('div', null, w.otherReasons.join('；')),
          )
        : null,
      h(
        'p',
        { class: 'lp-meta' },
        '没有原始数据或实验代码时请分别说明原因，例如“理论研究无数据”“仅理论证明”；材料会随论文归档，不会公开到数据集或模型库。',
      ),
    );
    return h(
      'div',
      null,
      h(
        'div',
        { class: 'lp-wizard-context' },
        h('h3', null, p.title || '未命名论文'),
        h(
          'span',
          { class: 'lp-meta lp-wizard-revision' },
          '版本 ' + (w.version || 1) + ' · 修订 ' + w.revision,
        ),
      ),
      materialDestination(
        p,
        w.target,
        (value) => {
          w.target = value;
        },
        null,
        '材料类别（上传到）',
      ),
      h(
        'div',
        { class: 'lp-materials-head' },
        h('h3', null, '已添加'),
        h(
          'span',
          { class: 'lp-meta' },
          '共 ' + allFiles.length + ' 个文件' + (allFiles.length ? ' · ' + fileSize(allBytes) : ''),
        ),
      ),
      filesSection(p, true, {
        prefix: 'lpw',
        showTitle: false,
        limit: w.fileLimit || 50,
        onMore: () => {
          w.fileLimit = Number(w.fileLimit || 50) + 50;
          renderWizard();
        },
      }),
      reasonNode,
    );
  }

  function wizardConfirmNode(w, p) {
    const candidates = wizardAdvisors(p);
    const advisor = p.advisor || (candidates.length === 1 ? candidates[0] : null);
    const authors = (p.authors || [])
      .map((a) => personText(a, ''))
      .filter(Boolean)
      .join('，');
    const nonDirs = (p.files || []).filter((f) => !f.isDir);
    const totalBytes = nonDirs.reduce((sum, f) => sum + Number(f.size || 0), 0);
    const dataFiles = categoryFiles(p, '02-原始数据');
    const codeFiles = categoryFiles(p, '04-实验代码');
    const reasonBoxes = [];
    if (!dataFiles.length)
      reasonBoxes.push(
        h(
          'div',
          { class: 'lp-reason-box' },
          h('strong', null, '未附原始数据'),
          h('div', null, w.missingData || '未填写说明'),
        ),
      );
    if (!codeFiles.length)
      reasonBoxes.push(
        h(
          'div',
          { class: 'lp-reason-box' },
          h('strong', null, '未附实验代码'),
          h('div', null, w.missingCode || '未填写说明'),
        ),
      );
    (w.otherReasons || []).forEach((r) =>
      reasonBoxes.push(h('div', { class: 'lp-reason-box' }, h('strong', null, '其他说明'), h('div', null, r))),
    );
    return h(
      'div',
      null,
      h(
        'div',
        { class: 'lp-confirm-block' },
        h('h4', null, p.title || '未命名论文'),
        h(
          'p',
          { class: 'lp-meta' },
          [authors, PUBLICATION[p.publicationStatus] || p.publicationStatus].filter(Boolean).join(' · '),
        ),
        h('p', { class: 'lp-meta' }, '版本 ' + (w.version || 1) + ' · 修订 ' + w.revision),
        h(
          'dl',
          { class: 'lp-confirm-meta' },
          h(
            'div',
            null,
            h('dt', null, '审核导师'),
            h('dd', null, advisor ? personOptionLabel(advisor, candidates) : '未绑定导师（送审前必须绑定）'),
          ),
          h(
            'div',
            null,
            h('dt', null, '材料总数'),
            h('dd', null, nonDirs.length + ' 个文件 · ' + fileSize(totalBytes)),
          ),
        ),
        h(
          'div',
          { class: 'lp-confirm-block' },
          h('h4', null, '材料清单'),
          filesSection(p, false, {
            prefix: 'lpc',
            showTitle: false,
            actions: false,
            readonlyMessage: null,
            limit: w.confirmLimit || 5,
            onMore: () => {
              w.confirmLimit = Number(w.confirmLimit || 5) + 20;
              renderWizard();
            },
          }),
        ),
        reasonBoxes.length
          ? h('div', { class: 'lp-confirm-block' }, h('h4', null, '缺项说明'), reasonBoxes)
          : null,
      ),
    );
  }

  return { markWizardDirty, openCreate, openWizard, renderWizard };
}
