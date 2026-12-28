// Submission UI owns presentation only. File identity, revision conflicts,
// storage destinations and the transition into review are independently checked.
export function createSubmission(
  {
    CATEGORY_LABELS,
    PAPER_TEXT,
    RESEARCH_MATERIALS,
    PUBLICATION,
    TEMPLATE_FOLDERS,
    categoryFiles,
    fileSize,
    folderPicker,
    h,
    personOptionLabel,
    personText,
    specificReasonValid,
  },
  { filesSection },
  { markWizardDirty, clearWizardError, renderWizard },
) {
  const fixed = [PAPER_TEXT, ...RESEARCH_MATERIALS.map((item) => item.folder)];
  const optional = TEMPLATE_FOLDERS.filter((folder) => !fixed.includes(folder));

  function destinationNode(w, p, newFolder, statuses) {
    const { location, select } = folderPicker(p, (path) => {
      w.target = path;
    });
    const current = w.target.split('/')[0];
    const choice = h('select', { name: 'category' });
    for (const key of optional) {
      choice.append(h('option', { value: key }, CATEGORY_LABELS[key]));
    }
    if (optional.includes(current)) choice.value = current;
    const extra = h('label', { class: 'lp-field' }, h('span', null, '补充材料类别'), choice);
    const group = h('div', { class: 'lp-choices', role: 'group', 'aria-label': '上传类别' });
    const buttons = [];
    const title = h('strong', { class: 'lp-destination', 'aria-live': 'polite' });
    function choose(key, target = key) {
      const other = !fixed.includes(key);
      extra.hidden = !other;
      const selected = other ? choice.value : key;
      buttons.forEach(({ button, key }) => {
        button.setAttribute('aria-pressed', String(key === (other ? '' : selected)));
      });
      title.textContent = '添加' + (selected === PAPER_TEXT ? '论文正文' : CATEGORY_LABELS[selected]);
      select(selected, target);
    }
    fixed.concat('').forEach((key, i) => {
      const count = key
        ? categoryFiles(p, key).length
        : optional.reduce((total, folder) => total + categoryFiles(p, folder).length, 0);
      const reason = RESEARCH_MATERIALS.find((item) => item.folder === key);
      const label = i === 0 ? '论文正文' : key ? CATEGORY_LABELS[key] : '补充材料';
      const status = h('span');
      if (count) status.textContent = count + ' 个文件';
      else if (!reason) status.textContent = key ? '必传' : '可选';
      else {
        const update = () => {
          status.textContent = specificReasonValid(w[reason.field]) ? '已说明' : '上传或说明';
        };
        update();
        statuses.set(reason.field, update);
      }
      const button = h(
        'button',
        {
          id: 'lp-choose-' + i,
          type: 'button',
          class: 'lp-category',
          onclick: () => {
            if (button.getAttribute('aria-pressed') === 'true') return;
            choose(key || choice.value);
          },
        },
        h('strong', null, label),
        status,
      );
      buttons.push({ button, key });
      group.append(button);
    });
    choice.addEventListener('change', () => choose(choice.value));
    choose(current, w.target);
    return h(
      'div',
      null,
      group,
      h('div', { class: 'lp-category-head' }, extra, location),
      h('div', { class: 'lp-target-row' }, title, newFolder),
    );
  }

  function reasonsNode(w, p, statuses) {
    const fields = [];
    for (const item of RESEARCH_MATERIALS) {
      const hasFiles = categoryFiles(p, item.folder).length > 0;
      // A saved explanation remains visible and editable if a later upload
      // supplies the missing category. Never silently drop earlier text.
      if (hasFiles && !w[item.field]?.trim()) continue;
      const name = CATEGORY_LABELS[item.folder];
      fields.push(
        h(
          'label',
          { class: 'lp-field' },
          h('span', null, name + (hasFiles ? '已上传，可修改或清空原说明' : '未上传的原因')),
          h(
            'textarea',
            {
              id: item.id,
              rows: '2',
              placeholder: item.example,
              'aria-required': String(!hasFiles),
              oninput: (event) => {
                w[item.field] = event.target.value;
                statuses.get(item.field)?.();
                markWizardDirty(w);
                clearWizardError(w);
              },
            },
            w[item.field] || '',
          ),
        ),
      );
    }
    if (w.otherReasons?.length)
      fields.push(
        h(
          'div',
          { class: 'lp-reason-box' },
          h('strong', null, '其他说明'),
          h('div', null, w.otherReasons.join('；')),
        ),
      );
    if (!fields.length) return null;
    const hasNotes = w.missingData || w.missingCode || w.otherReasons?.length;
    const details = h(
      'details',
      { class: 'lp-reasons', open: w.reasonsOpen },
      h('summary', null, hasNotes ? '查看或修改材料说明' : '没有原始数据或实验代码？填写说明'),
      h('div', { class: 'lp-reason-fields' }, fields),
    );
    details.addEventListener('toggle', () => {
      if (details.isConnected) w.reasonsOpen = details.open;
    });
    return details;
  }

  function wizardMaterialsNode(w, p) {
    const files = (p.files || []).filter((f) => !f.isDir);
    const bytes = files.reduce((n, f) => n + Number(f.size || 0), 0);
    const statuses = new Map();
    return h(
      'div',
      null,
      h('h3', { class: 'lp-wizard-context' }, p.title || '未命名论文'),
      filesSection(p, true, {
        prefix: 'lpw',
        showTitle: false,
        limit: w.fileLimit,
        destination: (newFolder) => destinationNode(w, p, newFolder, statuses),
        notes: reasonsNode(w, p, statuses),
        summary: h(
          'div',
          { class: 'lp-materials-head' },
          h('h3', null, '已添加'),
          h('span', { class: 'lp-meta' }, files.length + ' 个文件 · ' + fileSize(bytes)),
        ),
        onMore: () => {
          w.fileLimit += 50;
          renderWizard();
        },
      }),
    );
  }

  function wizardConfirmNode(w, p, candidates) {
    const advisor = p.advisor || (candidates.length === 1 ? candidates[0] : null);
    const authors = (p.authors || [])
      .map((a) => personText(a, ''))
      .filter(Boolean)
      .join('，');
    const nonDirs = (p.files || []).filter((f) => !f.isDir);
    const totalBytes = nonDirs.reduce((sum, f) => sum + Number(f.size || 0), 0);
    const reasonBoxes = RESEARCH_MATERIALS.filter((item) => w[item.field]?.trim()).map((item) =>
      h(
        'div',
        { class: 'lp-reason-box' },
        h(
          'strong',
          null,
          (categoryFiles(p, item.folder).length ? '已附' : '未附') + CATEGORY_LABELS[item.folder],
        ),
        h('div', null, w[item.field]),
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
          [authors, PUBLICATION[p.publicationStatus] || p.publicationStatus, p.publishedAt]
            .filter(Boolean)
            .join(' · '),
        ),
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
          ? h('div', { class: 'lp-confirm-block' }, h('h4', null, '材料说明'), reasonBoxes)
          : null,
      ),
    );
  }

  return { wizardMaterialsNode, wizardConfirmNode };
}
