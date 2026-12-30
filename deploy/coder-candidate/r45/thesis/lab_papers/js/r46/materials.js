export function createMaterials(
  { api, apiBase, render, setError, state },
  { canWrite, fileGroups, fileSize, h, materialDestination, relativeFilePath, shortUploadPath },
  {
    abandonUpload,
    chooseRestore,
    handleDrop,
    handleInput,
    handleRestoreInput,
    pendingUploads,
    retryUpload,
    submitBlocker,
  },
  { renderWizard },
  { openImport },
  { runOwnFileMutation, uploadTarget, wizardForPaper },
  { readMaterialsFields },
  { closeDialog, openDialog },
  { selector },
) {
  // Progress can change dozens of times per file. Only replace the text node,
  // leaving focus, IME composition and nested scroll containers alone.
  function reportProgress(item) {
    for (const node of document.querySelectorAll('[data-upload-progress]')) {
      if (node.getAttribute('data-upload-progress') === item.id) node.textContent = item.status;
    }
  }

  function downloadUrl(p, f) {
    return (
      apiBase +
      '/papers/' +
      encodeURIComponent(p.id) +
      '/download?fileId=' +
      encodeURIComponent(f.fileId || '')
    );
  }

  function categoryPicker(p, file, folder, relative) {
    const picker = selector(relative, folder);
    const w = wizardForPaper(p);
    const locked = () =>
      !w ||
      w !== state.wizard ||
      w.busy ||
      w.conflict ||
      w.ownInFlight ||
      w.step !== 2 ||
      !canWrite(state.detail) ||
      pendingUploads(p).length > 0;
    picker.disabled = Boolean(locked());
    picker.addEventListener('change', async () => {
      const target = picker.value;
      picker.value = folder;
      if (locked() || folder === target) return;
      readMaterialsFields(w);
      w.busy = true;
      w.error = '';
      renderWizard();
      try {
        const body = {
          fileId: file.fileId,
          version: p.version,
          path: target + '/' + relative,
          sourcePath: file.path,
        };
        await runOwnFileMutation(p, () => api('/papers/' + p.id + '/files/rename', { method: 'POST', body }));
      } catch (error) {
        w.error = error.message;
      } finally {
        w.busy = false;
        if (w === state.wizard) {
          renderWizard();
          if (w.error) document.getElementById('lp-wizard-error')?.scrollIntoView({ block: 'nearest' });
        }
      }
    });
    return h('label', { class: 'lp-file-category' }, '分类', picker);
  }

  function fileRowNode(p, f, folder, writable, actions) {
    const full = String(f.path || f.name || '');
    const short = relativeFilePath(full, folder);
    const buttons = [];
    if (actions && !f.isDir)
      buttons.push(
        h('button', { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => openFile(p, f) }, '预览'),
      );
    if (actions && !f.isDir)
      buttons.push(
        h(
          'a',
          {
            class: 'lp-btn lp-btn-small',
            href: downloadUrl(p, f),
            download: (full || 'download').split('/').pop(),
            rel: 'noopener',
          },
          '下载',
        ),
      );
    if (actions && writable)
      buttons.push(
        h(
          'button',
          { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => editMaterial(p, 'rename', f) },
          '移动或重命名',
        ),
      );
    if (actions && writable)
      buttons.push(
        h(
          'button',
          {
            type: 'button',
            class: 'lp-btn lp-btn-small lp-btn-danger',
            onclick: () => editMaterial(p, 'delete', f),
          },
          '删除',
        ),
      );
    return h(
      'li',
      { class: 'lp-file-row' + (f.isDir ? ' lp-file-dir' : '') },
      h(
        'div',
        { class: 'lp-file-main' },
        h('span', { class: 'lp-file-name', title: full }, (f.isDir ? '目录：' : '') + short),
        f.isDir ? null : h('span', { class: 'lp-file-size' }, fileSize(f.size)),
        writable && actions && !f.isDir && folder ? categoryPicker(p, f, folder, short) : null,
        h('details', { class: 'lp-file-full' }, h('summary', null, '完整路径'), h('code', null, full)),
      ),
      buttons.length ? h('div', { class: 'lp-file-actions' }, buttons) : null,
    );
  }

  function filesSection(p, writable, opts) {
    const o = opts || {};
    const prefix = o.prefix || 'lp';
    const showTitle = o.showTitle !== false;
    const showActions = o.actions !== false;
    const limit = Number(o.limit || 0);
    const pending = pendingUploads(p);
    const groups = fileGroups(p);
    let remaining = limit > 0 ? limit : Infinity;
    const shownGroups = [];
    let shownEntries = 0;
    for (const group of groups) {
      const entries = remaining > 0 ? group.entries.slice(0, remaining) : [];
      if (!entries.length) continue;
      shownGroups.push({ ...group, entries });
      shownEntries += entries.length;
      remaining -= entries.length;
      if (remaining <= 0) break;
    }
    const totalEntries = groups.reduce((sum, g) => sum + g.entries.length, 0);
    const fileInput = h('input', {
      id: prefix + '-file-input',
      'aria-label': '选择文件',
      tabindex: '-1',
      type: 'file',
      multiple: true,
      class: 'lp-sr-only',
      onchange: (e) => handleInput(e.target, false),
    });
    const dirInput = h('input', {
      id: prefix + '-dir-input',
      'aria-label': '选择文件夹',
      tabindex: '-1',
      type: 'file',
      multiple: true,
      webkitdirectory: true,
      directory: true,
      class: 'lp-sr-only',
      onchange: (e) => handleInput(e.target, true),
    });
    const restoreInput = h('input', {
      id: prefix + '-restore-input',
      'aria-label': '重新选择文件',
      tabindex: '-1',
      type: 'file',
      class: 'lp-sr-only',
      onchange: (e) => handleRestoreInput(e.target),
    });
    const more =
      totalEntries > shownEntries
        ? h(
            'button',
            {
              type: 'button',
              class: 'lp-btn lp-btn-small',
              onclick: () => {
                if (typeof o.onMore === 'function') o.onMore();
                else {
                  state.fileLimit = (state.wizard ? state.wizard.fileLimit : state.fileLimit || 50) + 100;
                  if (state.wizard) {
                    state.wizard.fileLimit = state.fileLimit;
                    renderWizard();
                  } else render();
                }
              },
            },
            '显示更多（已显示 ' + shownEntries + ' / ' + totalEntries + '）',
          )
        : null;
    return h(
      'section',
      { class: 'lp-section lp-materials' },
      showTitle ? h('h3', null, o.title || '论文材料（只读）') : null,
      writable && o.destination
        ? o.destination(
            h(
              'button',
              {
                type: 'button',
                class: 'lp-btn lp-btn-small lp-btn-quiet',
                onclick: () => editMaterial(p, 'mkdir'),
              },
              '新建目录',
            ),
          )
        : null,
      writable
        ? h(
            'div',
            {
              class: 'lp-drop',
              ondragover: (e) => e.preventDefault(),
              ondrop: (e) => {
                e.preventDefault();
                handleDrop(e.dataTransfer);
              },
            },
            h('p', null, '拖入文件或整个文件夹，保留目录结构'),
            h(
              'div',
              { class: 'lp-upload-buttons' },
              h(
                'button',
                { type: 'button', class: 'lp-btn lp-btn-primary', onclick: () => fileInput.click() },
                '选择文件',
              ),
              h('button', { type: 'button', class: 'lp-btn', onclick: () => dirInput.click() }, '选择文件夹'),
              h('button', { type: 'button', class: 'lp-btn', onclick: openImport }, '从网盘选取'),
            ),
            fileInput,
            dirInput,
            restoreInput,
          )
        : o.readonlyMessage === null
          ? null
          : h('p', { class: 'lp-readonly' }, o.readonlyMessage || '当前版本只读。'),
      pending.length
        ? h('div', { class: 'lp-banner lp-banner-warn', role: 'alert' }, submitBlocker(p))
        : null,
      pending.length
        ? h(
            'ul',
            { class: 'lp-uploads' },
            pending.slice(0, 20).map((u) =>
              h(
                'li',
                null,
                h(
                  'span',
                  { class: 'lp-upload-path', title: u.targetPath },
                  shortUploadPath(u.targetPath) + ' · ',
                  h('span', { 'data-upload-progress': u.id }, u.status || '排队中'),
                ),
                u.phase === 'needs-file'
                  ? h(
                      'button',
                      {
                        type: 'button',
                        class: 'lp-btn lp-btn-small',
                        onclick: () => chooseRestore(u, prefix + '-restore-input'),
                      },
                      '重新选择文件',
                    )
                  : null,
                u.phase === 'failed'
                  ? h(
                      'button',
                      { type: 'button', class: 'lp-btn lp-btn-small', onclick: () => retryUpload(u) },
                      '重试',
                    )
                  : null,
                u.phase === 'failed' || u.phase === 'needs-file'
                  ? h(
                      'button',
                      {
                        type: 'button',
                        class: 'lp-btn lp-btn-small lp-btn-danger',
                        onclick: () => abandonUpload(u),
                      },
                      '放弃',
                    )
                  : null,
              ),
            ),
          )
        : null,
      pending.length > 20
        ? h('p', { class: 'lp-meta' }, '另有 ' + (pending.length - 20) + ' 个文件，按顺序处理。')
        : null,
      o.notes || null,
      shownGroups.length ? o.summary || null : null,
      shownGroups.length
        ? h(
            'div',
            { class: 'lp-file-groups' },
            shownGroups.map((group) =>
              h(
                'section',
                { class: 'lp-file-group' },
                h(
                  'div',
                  { class: 'lp-file-group-head' },
                  h('strong', null, group.label),
                  h(
                    'span',
                    { class: 'lp-meta' },
                    group.files.length + ' 个文件' + (group.files.length ? ' · ' + fileSize(group.size) : ''),
                  ),
                ),
                h(
                  'ul',
                  { class: 'lp-files' },
                  group.entries.map((f) => fileRowNode(p, f, group.folder, writable, showActions)),
                ),
              ),
            ),
          )
        : writable
          ? null
          : h('p', { class: 'lp-empty' }, '暂无材料。'),
      more,
    );
  }

  function openFile(p, f) {
    const url = downloadUrl(p, f);
    window.open(url, '_blank', 'noopener');
  }

  function editMaterial(p, action, item) {
    if (!canWrite(p)) {
      setError('当前材料只读');
      return;
    }
    const wizard = wizardForPaper(p);
    if (wizard) readMaterialsFields(wizard);
    const deleting = action === 'delete';
    const kind = !item || item.isDir ? '目录' : '文件';
    const title = deleting ? '删除' + kind : item ? '移动或重命名' : '新建目录';
    const original = item ? item.path : '';
    const parts = original.split('/');
    const basename = parts.pop();
    let target = item ? parts.join('/') : uploadTarget(p);
    const name = h('input', {
      type: 'text',
      name: 'name',
      value: basename,
      required: true,
      autocomplete: 'off',
    });
    const message = h('div', { class: 'lp-banner lp-banner-error', role: 'alert', hidden: true });
    const cancel = h('button', { type: 'button', class: 'lp-btn', onclick: () => closeDialog() }, '取消');
    const submit = h(
      'button',
      {
        type: 'submit',
        class: 'lp-btn ' + (deleting ? 'lp-btn-danger' : 'lp-btn-primary'),
      },
      deleting ? '删除' : item ? '保存' : '创建',
    );
    const form = h(
      'form',
      { class: 'lp-form' },
      deleting
        ? h('p', { class: 'lp-remove-path' }, shortUploadPath(original))
        : [
            h('label', { class: 'lp-field' }, h('span', null, kind + '名'), name),
            materialDestination(
              p,
              target,
              (value) => {
                target = value;
              },
              item,
            ),
          ],
      message,
      h('div', { class: 'lp-dialog-actions' }, cancel, submit),
    );
    const dialog = openDialog(title, form, { class: 'lp-material-editor' });
    const close = dialog.querySelector('.lp-dialog-close');
    dialog.setAttribute('aria-label', title);
    if (deleting) cancel.focus();
    else {
      name.focus();
      const dot = basename.lastIndexOf('.');
      name.setSelectionRange(0, item && !item.isDir && dot > 0 ? dot : basename.length);
    }

    function error(text) {
      message.textContent = text;
      message.hidden = false;
    }

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      const value = name.value.trim().normalize('NFC');
      const path = target ? target + '/' + value : value;
      if (!deleting) {
        if (!value || value.includes('/') || value.includes('\\') || value === '..' || value === '.') {
          error('请填写单个名称，位置可在下方选择。');
          name.focus();
          return;
        }
        if (path === original) {
          closeDialog();
          return;
        }
      }

      const body = { version: p.version };
      if (item) body.fileId = item.fileId;
      if (!deleting) body.path = path;
      if (item?.isDir && pendingUploads(p).some((upload) => upload.targetPath?.startsWith(original + '/'))) {
        error('目录中还有未完成的上传，请先完成或取消上传。');
        return;
      }
      const routes = { mkdir: '/files/mkdir', rename: '/files/rename', delete: '/files/delete' };
      const activeTarget = uploadTarget(p);
      close.disabled = cancel.disabled = submit.disabled = true;
      message.hidden = true;
      dialog.setAttribute('aria-busy', 'true');
      try {
        await runOwnFileMutation(p, () => api('/papers/' + p.id + routes[action], { method: 'POST', body }));
        if (wizard && wizard === state.wizard) {
          if (!item) wizard.target = path;
          else if (item.isDir && (activeTarget === original || activeTarget.startsWith(original + '/'))) {
            wizard.target = deleting ? target : path + activeTarget.slice(original.length);
          }
        }
        if (dialog.isConnected) closeDialog(true);
      } catch (err) {
        error(err.message);
      } finally {
        close.disabled = cancel.disabled = submit.disabled = false;
        dialog.removeAttribute('aria-busy');
      }
    });
  }

  return { filesSection, reportProgress };
}
