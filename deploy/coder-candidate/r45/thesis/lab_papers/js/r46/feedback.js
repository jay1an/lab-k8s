// Only the reviewer receives change keys for the current review round.
// Read values from the current paper, never from a stored copy of the draft.
export function createFeedback({
  CATEGORY_LABELS,
  PUBLICATION,
  authorsText,
  h,
  latestReturnInfo,
  personText,
}) {
  function changes(p) {
    const diff = p.reviewChanges;
    if (!diff) return h('p', { class: 'lp-meta' }, '上次退回时未记录差异，请核对下方材料。');
    const rows = [];
    const fields = {
      title: ['标题', p.title],
      authors: ['作者', authorsText(p.authors)],
      advisor: ['审核导师', personText(p.advisor)],
      venue: ['刊物或会议', p.venue],
      doi: ['DOI', p.doi],
      project: ['项目编号', p.project],
      publishedAt: ['发表日期', p.publishedAt],
      publicationStatus: ['发表状态', PUBLICATION[p.publicationStatus]],
      notes: ['备注', p.notes],
      missingReasons: ['缺项说明', p.missingReasons?.join('、')],
    };
    for (const key of diff.fields) {
      const [name, value] = fields[key] || ['其他信息', '请核对详情'];
      rows.push(h('li', null, h('span', null, name), h('p', null, value || '已清空')));
    }
    if (diff.materials.length) {
      const names = diff.materials.map((name) => CATEGORY_LABELS[name] || '其他文件');
      rows.push(h('li', null, h('span', null, '附件'), h('p', null, names.join('、'))));
    }
    return h(
      'div',
      { class: 'lp-changes' },
      h('h3', null, '本次修改'),
      rows.length ? h('ul', null, rows) : h('p', null, '未发现基本信息或附件变化。'),
    );
  }

  function feedback(p, openWizard, actionButton) {
    const info = latestReturnInfo(p);
    if (!info) return null;
    const reviewing = p.state === 'review';
    const heading = reviewing
      ? '上次退回意见'
      : p.revisionPending
        ? '原版本已保存，请继续创建新版本'
        : '导师退回意见';
    return h(
      'section',
      { class: 'lp-return' + (reviewing ? ' lp-recheck' : ''), 'aria-label': heading },
      h(
        'div',
        { class: 'lp-feedback-head' },
        h('h3', null, heading),
        h('span', { class: 'lp-meta' }, info.actor + ' · ' + info.at),
      ),
      h('p', { class: 'lp-return-reason' }, info.reason),
      reviewing ? changes(p) : null,
      !reviewing && p.actions.includes('submit')
        ? h(
            'div',
            { class: 'lp-return-actions' },
            h('button', { type: 'button', class: 'lp-btn', onclick: () => openWizard(p, 1) }, '编辑基本信息'),
            h('button', { type: 'button', class: 'lp-btn', onclick: () => openWizard(p, 2) }, '补交材料'),
            actionButton('finish', '结束本次送审'),
          )
        : null,
    );
  }

  function reminder(p) {
    const info = latestReturnInfo(p);
    if (!info) return null;
    return h('div', { class: 'lp-edit-feedback' }, h('strong', null, '导师意见'), h('p', null, info.reason));
  }
  return { feedback, reminder };
}
