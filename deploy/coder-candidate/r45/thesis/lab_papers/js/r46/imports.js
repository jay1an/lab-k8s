export function createImports(
  { api, requestToken, setError, state },
  { runOwnFileMutation, uploadTarget },
  { canWrite, fileSize, h },
  { openDialog },
) {
  function davUrl(path) {
    const uid = state.profile && state.profile.uid;
    const clean = String(path || '').replace(/^\/+|\/+$/g, '');
    return (
      window.location.origin +
      '/remote.php/dav/files/' +
      encodeURIComponent(uid || '') +
      '/' +
      clean.split('/').filter(Boolean).map(encodeURIComponent).join('/')
    );
  }

  function davRoot(source) {
    if (source === 'datasets') return 'datasets';
    if (source === 'models') return 'models';
    return 'Documents';
  }

  function importTarget(entry) {
    const root = davRoot(state.davSource);
    let rel = entry.path;
    if (rel === root) rel = '';
    else if (rel.startsWith(root + '/')) rel = rel.slice(root.length + 1);
    return uploadTarget(state.detail) + (rel ? '/' + rel : '/' + (entry.name || 'imported'));
  }

  function davParse(xml, path) {
    const out = [];
    const responses = Array.from(xml.getElementsByTagNameNS('DAV:', 'response'));
    for (const response of responses) {
      const hrefNode = response.getElementsByTagNameNS('DAV:', 'href')[0];
      if (!hrefNode) continue;
      let decoded = '';
      try {
        decoded = decodeURIComponent(hrefNode.textContent || '');
      } catch {
        decoded = hrefNode.textContent || '';
      }
      const name = decoded.split('/').filter(Boolean).pop() || '';
      if (!name) continue;
      const isDir = response.getElementsByTagNameNS('DAV:', 'collection').length > 0;
      const childPath = path ? path + '/' + name : name;
      if (childPath === path || decoded.replace(/\/+$/, '') === '/' + path.replace(/^\/+/, '')) continue;
      let fileId = '';
      try {
        fileId =
          (response.getElementsByTagNameNS('http://owncloud.org/ns', 'fileid')[0] || {}).textContent || '';
      } catch {}
      if (!fileId) {
        const n = response.getElementsByTagName('oc:fileid')[0];
        if (n) fileId = n.textContent || '';
      }
      const sizeNode = response.getElementsByTagNameNS('DAV:', 'getcontentlength')[0];
      out.push({
        name,
        path: childPath,
        isDir,
        fileId: String(fileId || '').trim(),
        size: sizeNode ? Number(sizeNode.textContent || 0) : 0,
      });
    }
    return out.sort((a, b) => (a.isDir === b.isDir ? a.name.localeCompare(b.name) : a.isDir ? -1 : 1));
  }

  async function davList(path) {
    const body =
      '<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:prop><d:resourcetype/><d:getcontentlength/><oc:fileid/></d:prop></d:propfind>';
    const res = await fetch(davUrl(path), {
      method: 'PROPFIND',
      credentials: 'same-origin',
      headers: {
        Depth: '1',
        'Content-Type': 'application/xml',
        ...(requestToken ? { requesttoken: requestToken } : {}),
      },
      body,
    });
    if (!res.ok) throw new Error('无法读取目录（' + res.status + '），请确认已登录且有权限');
    const xml = new DOMParser().parseFromString(await res.text(), 'application/xml');
    return davParse(xml, path);
  }

  function renderImportList() {
    const host = document.getElementById('lp-dav-list');
    if (!host) return;
    const fail = document.getElementById('lp-dav-failures');
    host.replaceChildren();
    if (!state.davEntries.length) host.append(h('p', { class: 'lp-empty' }, '此目录没有可读取文件。'));
    else
      host.append(
        h(
          'ul',
          { class: 'lp-dav-list' },
          state.davEntries.map((entry) =>
            h(
              'li',
              null,
              h(
                'span',
                { class: 'lp-file-path' },
                (entry.isDir ? '📁 ' : '📄 ') + entry.name + (entry.isDir ? '' : ' · ' + fileSize(entry.size)),
              ),
              entry.isDir
                ? h(
                    'button',
                    {
                      type: 'button',
                      class: 'lp-btn lp-btn-small',
                      onclick: () => {
                        state.davPath = entry.path;
                        void browseDav();
                      },
                    },
                    '进入',
                  )
                : null,
              entry.isDir
                ? h(
                    'button',
                    {
                      type: 'button',
                      class: 'lp-btn lp-btn-small',
                      onclick: () => {
                        void importDavDirectory(entry.path);
                      },
                    },
                    '递归导入目录',
                  )
                : null,
              !entry.isDir
                ? h(
                    'button',
                    {
                      type: 'button',
                      class: 'lp-btn lp-btn-small',
                      onclick: () => {
                        void importDavFile(entry);
                      },
                    },
                    '导入',
                  )
                : null,
            ),
          ),
        ),
      );
    if (fail) fail.textContent = state.davFailures.length ? '失败项：' + state.davFailures.join('；') : '';
  }

  async function browseDav() {
    state.davFailures = [];
    const host = document.getElementById('lp-dav-list');
    if (host) host.textContent = '正在读取…';
    try {
      state.davEntries = await davList(state.davPath);
      state.error = '';
    } catch (e) {
      state.davEntries = [];
      state.error = e.message;
      state.davFailures = [e.message];
    }
    const label = document.getElementById('lp-dav-path-label');
    if (label)
      label.textContent =
        (state.davSource === 'personal'
          ? '个人文件'
          : state.davSource === 'datasets'
            ? '公共数据集'
            : '公共模型') +
        ' / ' +
        state.davPath;
    renderImportList();
  }

  async function importNode(nodeId, targetPath) {
    const p = state.detail;
    if (!p) return;
    const n = Number(nodeId);
    if (!Number.isInteger(n) || n <= 0) throw new Error('文件没有有效的 oc:fileid');
    await api('/papers/' + p.id + '/files/import', { method: 'POST', body: { nodeId: n, path: targetPath } });
  }

  async function importDavFile(entry) {
    if (!state.detail || !canWrite(state.detail)) {
      setError('当前状态材料只读');
      return;
    }
    try {
      const p = state.detail;
      await runOwnFileMutation(p, () => importNode(entry.fileId, importTarget(entry)));
      state.davFailures = state.davFailures.filter((x) => !x.includes(entry.name));
      renderImportList();
    } catch (e) {
      state.davFailures.push(entry.name + '：' + e.message);
      renderImportList();
    }
  }

  async function importDavDirectory(path) {
    if (!state.detail || !canWrite(state.detail)) {
      setError('当前状态材料只读');
      return;
    }
    async function walk(dir, selected) {
      const entries = await davList(dir);
      for (const entry of entries) {
        if (entry.isDir) await walk(entry.path, selected);
        else selected.push(entry);
      }
    }
    const selected = [];
    try {
      await walk(path, selected);
    } catch (e) {
      state.davFailures.push(path + '：' + e.message);
      renderImportList();
      return;
    }
    for (const entry of selected) {
      try {
        const p = state.detail;
        await runOwnFileMutation(p, () => importNode(entry.fileId, importTarget(entry)));
        if (state.wizard && state.wizard.conflict) break;
      } catch (e) {
        state.davFailures.push(entry.name + '：' + e.message);
        renderImportList();
      }
    }
    renderImportList();
  }

  async function openImport() {
    const p = state.detail;
    if (!p || !canWrite(p)) {
      setError('当前状态材料只读');
      return;
    }
    state.davSource = 'personal';
    state.davPath = davRoot('personal');
    state.davEntries = [];
    state.davFailures = [];
    const content = h(
      'div',
      { class: 'lp-import' },
      h(
        'div',
        { class: 'lp-filters' },
        h(
          'label',
          { class: 'lp-field lp-field-inline' },
          h('span', null, '来源'),
          h(
            'select',
            {
              onchange: (e) => {
                state.davSource = e.target.value;
                state.davPath = davRoot(state.davSource);
                void browseDav();
              },
            },
            h('option', { value: 'personal' }, '个人文件（Documents）'),
            h('option', { value: 'datasets' }, '公共数据集（只读）'),
            h('option', { value: 'models' }, '公共模型（只读）'),
          ),
        ),
      ),
      h(
        'div',
        { class: 'lp-filters' },
        h('span', { id: 'lp-dav-path-label', class: 'lp-meta' }, '正在读取…'),
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn lp-btn-small',
            onclick: () => {
              void browseDav();
            },
          },
          '刷新',
        ),
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn lp-btn-small',
            onclick: () => {
              state.davPath = davRoot(state.davSource);
              void browseDav();
            },
          },
          '返回根',
        ),
      ),
      h(
        'p',
        { class: 'lp-meta' },
        'Documents 是个人 Nextcloud 空间；草稿、审核快照和正式档案在独立私有空间，不需要手工建目录。这里只枚举你当前选择且有权限的目录；每个文件使用 Nextcloud oc:fileid 导入，不要求手填节点编号。',
      ),
      h('div', { id: 'lp-dav-list', class: 'lp-dav-list' }, '正在读取…'),
      h('div', { id: 'lp-dav-failures', class: 'lp-banner lp-banner-warn', role: 'status' }),
    );
    openDialog('从个人文件或公共库选择', content);
    await browseDav();
  }

  return { openImport };
}
