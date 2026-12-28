// One picker owns one destination. A delayed response must never replace the
// contents of a new folder or write a selection into another paper.
export function createImports(
  page,
  { runOwnFileMutation, uploadTarget },
  { canWrite, fileSize, h },
  { openDialog },
  dav,
) {
  const { api, setError, state } = page;
  const list = dav.createListing(page);
  const locations = new Map([
    ['Documents', '个人文档'],
    ['我的项目', '我的项目'],
    ['训练结果', '训练结果'],
    ['我的实验文件', '我的实验文件'],
    ['datasets', '数据集'],
    ['models', '模型库'],
  ]);

  function openImport() {
    const paper = state.detail;
    if (!canWrite(paper)) return setError('当前版本只读');
    const target = uploadTarget(paper);
    const button = (text, onclick, primary = false) =>
      h(
        'button',
        {
          type: 'button',
          class: 'lp-btn lp-btn-small' + (primary ? ' lp-btn-primary' : ''),
          onclick,
        },
        text,
      );
    const choice = h('select', { 'aria-label': '网盘位置', onchange: () => browse(choice.value) });
    const parent = button('上一级', () => browse(path.split('/').slice(0, -1).join('/')));
    const refresh = button('刷新', () => browse(path));
    const pathLabel = h('span', { class: 'lp-dav-path' });
    const host = h('div', { class: 'lp-dav-entries' });
    const status = h('div', { class: 'lp-dav-result', role: 'status' });
    const content = h(
      'div',
      { class: 'lp-import' },
      h('div', { class: 'lp-dav-controls' }, choice, parent, refresh),
      pathLabel,
      host,
      status,
      h('p', { class: 'lp-meta' }, '导入到 ' + target + '，原文件保持不变。'),
    );
    const dialog = openDialog('从网盘选取', content);
    let path = '',
      sequence = 0,
      busy = false;
    const active = () =>
      dialog.isConnected &&
      state.detail?.id === paper.id &&
      state.detail.version === paper.version &&
      canWrite(state.detail) &&
      !state.wizard?.conflict;

    function sourceOptions(entries) {
      const visible = new Set(entries.filter((e) => e.isDir).map((e) => e.name));
      const roots = Array.from(locations).filter(([dir]) => visible.has(dir));
      choice.replaceChildren(
        h('option', { value: '' }, '全部文件'),
        ...roots.map(([dir, label]) => h('option', { value: dir }, label)),
      );
    }

    function navigation() {
      const root = path.split('/')[0];
      choice.value = locations.has(root) ? root : '';
      choice.disabled = busy;
      refresh.disabled = busy;
      parent.disabled = busy || !path;
      pathLabel.textContent = path ? '全部文件 / ' + path.replaceAll('/', ' / ') : '全部文件';
      dialog.setAttribute('aria-busy', String(busy));
      const close = dialog.querySelector('.lp-dialog-close');
      if (close) close.disabled = busy;
    }

    function rows(entries) {
      if (!entries.length) return h('p', { class: 'lp-empty' }, '这个目录是空的。');
      return h(
        'ul',
        { class: 'lp-dav-list' },
        entries.map((entry) =>
          h(
            'li',
            null,
            entry.isDir
              ? h(
                  'button',
                  { type: 'button', class: 'lp-dav-folder', onclick: () => browse(entry.path) },
                  entry.name,
                )
              : h(
                  'div',
                  { class: 'lp-dav-file' },
                  h('span', null, entry.name),
                  h('small', null, fileSize(entry.size)),
                ),
            button(entry.isDir ? '导入文件夹' : '导入', () => prepare(entry)),
          ),
        ),
      );
    }

    async function browse(destination) {
      if (busy || !active()) return;
      const request = ++sequence;
      path = destination;
      status.replaceChildren();
      host.textContent = '正在读取…';
      navigation();
      try {
        const entries = await list(path);
        if (request !== sequence || !active()) return;
        if (!path) sourceOptions(entries);
        navigation();
        host.replaceChildren(rows(entries));
      } catch (error) {
        if (request === sequence && active()) host.textContent = error.message;
      }
    }

    async function prepare(entry) {
      if (!active() || busy) return;
      if (!entry.isDir) return copy([{ ...entry, relative: entry.name }]);
      const request = ++sequence;
      host.textContent = '正在统计文件…';
      status.replaceChildren();
      const current = () => request === sequence && active();
      try {
        const files = await dav.directoryPlan(entry, list, current);
        if (!current()) return;
        const size = files.reduce((n, f) => n + f.size, 0);
        const confirm = files.length ? button('确认导入', () => copy(files), true) : null;
        host.replaceChildren(
          h(
            'div',
            { class: 'lp-dav-plan' },
            h('strong', null, entry.name),
            h(
              'p',
              null,
              files.length
                ? files.length + ' 个文件，共 ' + fileSize(size) + '。保留目录结构，跳过同名文件。'
                : '没有可导入的文件。',
            ),
            button('返回', () => browse(path)),
            confirm,
          ),
        );
      } catch (error) {
        if (current()) host.textContent = error.message;
      }
    }

    async function copy(files) {
      if (!active() || busy) return;
      sequence++;
      busy = true;
      navigation();
      let count = 0,
        stop = false;
      const failures = [];
      const progress = h('p', { role: 'status' });
      const halt = button('停止导入', () => {
        stop = true;
        halt.disabled = true;
      });
      host.replaceChildren(progress);
      if (files.length > 1) host.append(halt);
      status.replaceChildren();
      try {
        for (const entry of files) {
          if (stop || !active()) break;
          progress.textContent =
            '正在导入 ' + (count + failures.length + 1) + ' / ' + files.length + ' · ' + entry.name;
          try {
            const nodeId = Number(entry.fileId);
            if (!Number.isSafeInteger(nodeId) || nodeId <= 0) throw new Error('文件暂时不可读');
            const body = { nodeId, path: (target + '/' + entry.relative).normalize('NFC'), version: paper.version };
            await runOwnFileMutation(paper, () =>
              api('/papers/' + encodeURIComponent(paper.id) + '/files/import', {
                method: 'POST',
                body,
              }),
            );
            count++;
          } catch (error) {
            failures.push(entry.relative + ' · ' + error.message);
            if (error.code === 'conflict' || error.status === 403) break;
          }
        }
      } finally {
        busy = false;
        navigation();
      }
      if (!dialog.isConnected) return;
      const total = '已导入 ' + count + ' / ' + files.length + ' 个文件';
      if (active()) await browse(path);
      else host.textContent = '论文已更新，请关闭窗口核对。';
      status.replaceChildren(h('strong', null, total));
      if (failures.length)
        status.append(
          h(
            'details',
            null,
            h('summary', null, '未导入 ' + failures.length + ' 个'),
            h(
              'ul',
              null,
              failures.map((message) => h('li', null, message)),
            ),
          ),
        );
    }

    void browse('');
  }

  return { openImport };
}
