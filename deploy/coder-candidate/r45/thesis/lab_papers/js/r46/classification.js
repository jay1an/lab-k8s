// Suggestions are local. A chosen directory (including a dropped folder) and
// a transfer which is being resumed always keep their original destinations.
function suggest(name, fallback) {
  if (/\.(?:py|ipynb|r|m|jl|sh|java|cu|cpp|c|h)$/i.test(name)) return '04-实验代码';
  if (/\.(?:csv|tsv|xlsx?|parquet|npy|npz|hdf5|h5|mat)$/i.test(name)) return '02-原始数据';
  if (/\.(?:safetensors|pt|pth|onnx|ckpt)$/i.test(name)) return '05-模型与参数';
  return fallback;
}

export function createClassification(
  { state },
  { h, TEMPLATE_FOLDERS, PAPER_TEXT, CATEGORY_LABELS, fileSize },
  { openDialog, closeDialog },
) {
  function selector(filename, current) {
    const choices = TEMPLATE_FOLDERS.map((folder) =>
      h('option', { value: folder }, folder === PAPER_TEXT ? '论文正文' : CATEGORY_LABELS[folder]),
    );
    const select = h('select', { 'aria-label': filename + ' 的材料分类' }, choices);
    select.value = current;
    return select;
  }

  function choose(paper, target, entries, enqueue) {
    if (
      !state.wizard ||
      entries.length < 2 ||
      target !== PAPER_TEXT ||
      entries.some((item) => item.path.includes('/'))
    ) {
      return enqueue(entries);
    }
    const proposed = entries.map((entry) => suggest(entry.file.name, target));
    if (new Set(proposed).size < 2) return enqueue(entries);

    const wizard = state.wizard;
    const selected = proposed.slice();
    const list = h('ul', { class: 'lp-class-list' });
    const summary = h('p', { class: 'lp-meta', role: 'status' });
    const more = h('button', { type: 'button', class: 'lp-btn' }, '显示更多');
    const batch = selector('全部文件', target);
    batch.prepend(
      h('option', { value: '' }, '按文件建议分类'),
      h('option', { value: 'custom', disabled: true }, '已逐项调整'),
    );
    batch.value = '';

    function count() {
      const totals = new Map();
      for (const key of selected) totals.set(key, (totals.get(key) || 0) + 1);
      summary.textContent = Array.from(
        totals,
        ([key, n]) => (key === PAPER_TEXT ? '论文正文' : CATEGORY_LABELS[key]) + ' ' + n,
      ).join(' · ');
    }

    function showNext() {
      const limit = Math.min(entries.length, list.childElementCount + 50);
      for (let i = list.childElementCount; i < limit; i++) {
        const { file } = entries[i];
        const category = selector(file.name, selected[i]);
        category.addEventListener('change', () => {
          selected[i] = category.value;
          batch.value = 'custom';
          count();
        });
        list.append(
          h(
            'li',
            null,
            h(
              'div',
              null,
              h('strong', null, file.name),
              h('span', { class: 'lp-meta' }, fileSize(file.size)),
            ),
            category,
          ),
        );
      }
      more.hidden = limit === entries.length;
    }

    batch.addEventListener('change', () => {
      for (let i = 0; i < entries.length; i++) selected[i] = batch.value || proposed[i];
      list.querySelectorAll('select').forEach((el, index) => {
        el.value = selected[index];
      });
      count();
    });
    more.addEventListener('click', showNext);
    count();
    showNext();
    const apply = () => {
      if (!dialog.isConnected) return;
      closeDialog(true);
      if (state.wizard !== wizard || state.detail?.id !== paper.id || wizard.step !== 2) return;
      enqueue(entries.map((item, i) => ({ ...item, category: selected[i] })));
    };
    const footer = h(
      'div',
      { class: 'lp-dialog-actions' },
      h('button', { type: 'button', class: 'lp-btn', onclick: () => closeDialog() }, '取消'),
      h(
        'button',
        { type: 'button', class: 'lp-btn lp-btn-primary', onclick: apply },
        '上传 ' + entries.length + ' 个文件',
      ),
    );
    const body = h(
      'div',
      { class: 'lp-classification' },
      h('label', null, h('span', null, '批量设置'), batch),
      summary,
      list,
      more,
    );
    const dialog = openDialog('确认材料分类', body, { class: 'lp-classifier', footer });
  }
  return { selector, choose };
}
