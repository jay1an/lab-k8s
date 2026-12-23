(function () {
  'use strict';

  function init() {
    const root = document.getElementById('lab-library-app');
    if (!root || !window.OC || root.dataset.allowed !== '1') return;
    const library = root.dataset.library;
    const uid = OC.getCurrentUser().uid;
    const token = document.head.dataset.requesttoken || OC.requestToken || '';
    const headers = {requesttoken: token, 'X-Requested-With': 'XMLHttpRequest'};
    const el = id => document.getElementById('lab-library-' + id);
    const node = (tag, text, css) => {
      const item = document.createElement(tag);
      if (text) item.textContent = text;
      if (css) item.className = css;
      return item;
    };
    function button(label, click) {
      const item = node('button', label);
      item.type = 'button';
      item.addEventListener('click', click);
      return item;
    }
    const join = (...parts) => parts.filter(Boolean).join('/');
    const valid = part => part.length && !part.startsWith('.') && !/[\\/\0]/.test(part) && new TextEncoder().encode(part).length <= 255;
    const validPath = value => !value || value.split('/').every(valid);
    const bytes = size => {
      let unit = 0;
      while (size >= 1024 && unit < 5) { size /= 1024; unit++; }
      return Number(size.toFixed(1)) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB', 'PiB'][unit];
    };
    function error(message = '') {
      el('error').textContent = message;
      el('error').hidden = !message;
    }

    // Directory navigation is independent of the upload destination captured by the picker.
    const body = el('list').tBodies[0];
    const search = el('search');
    const subdir = el('subdir');
    const filePicker = el('file');
    const folderPicker = el('folder');
    const supportsFolder = 'webkitdirectory' in folderPicker;
    el('upload-folder').hidden = !supportsFolder;
    if (!supportsFolder) el('empty').querySelector('p').textContent = '可以一次选择多个文件上传。';
    let current, visible, listing, rows = [], usable = false;
    const collator = new Intl.Collator('zh-CN', {numeric: true, sensitivity: 'base'});
    const dav = path => (OC.webroot || '') + '/remote.php/dav/files/' + encodeURIComponent(uid) + '/'
      + join(library, path).split('/').map(encodeURIComponent).join('/');
    const browseURL = path => OC.generateUrl('/apps/lab_library/' + library) + (path ? '?path=' + encodeURIComponent(path) : '');
    function directoryLink(label, path) {
      const item = node('a', label);
      item.href = browseURL(path);
      item.addEventListener('click', evt => {
        if (evt.ctrlKey || evt.metaKey || evt.shiftKey || evt.altKey || evt.button) return;
        evt.preventDefault();
        history.pushState(null, '', item.href);
        openPath();
      });
      return item;
    }
    function breadcrumbs() {
      const crumbs = el('breadcrumb');
      const parts = [library, ...(current ? current.split('/') : [])];
      crumbs.replaceChildren();
      for (const [index, part] of parts.entries()) {
        const link = index + 1 < parts.length ? directoryLink(part, parts.slice(1, index + 1).join('/')) : node('span', part);
        if (index) crumbs.append(node('span', '/', 'll-separator'));
        if (index + 1 === parts.length) link.setAttribute('aria-current', 'page');
        crumbs.append(link);
      }
      el('files').href = OC.generateUrl('/apps/files/files') + '?dir=' + encodeURIComponent('/' + join(library, current));
      el('files').hidden = false;
    }

    function showRows(limit = 100) {
      visible = limit;
      const query = search.value.trim().toLocaleLowerCase();
      const matched = query ? rows.filter(row => row.name.toLocaleLowerCase().includes(query)) : rows;
      el('size').textContent = query ? '找到 ' + matched.length + ' 项' : '共 ' + rows.length + ' 项';
      const message = el('status');
      el('list').hidden = !matched.length;
      el('empty').hidden = !!rows.length;
      message.hidden = !rows.length || !!matched.length;
      message.replaceChildren();
      if (!message.hidden) message.append('没有匹配的文件', button('清除搜索', () => {
        search.value = ''; showRows(); search.focus();
      }));
      search.disabled = !rows.length;
      search.hidden = !rows.length;
      const more = el('more');
      more.hidden = matched.length <= visible;
      more.textContent = '显示更多（还有 ' + Math.max(0, matched.length - visible) + ' 项）';
      const table = document.createDocumentFragment();
      for (const entry of matched.slice(0, visible)) {
        const row = node('tr');
        const name = node('td'), action = node('td');
        const path = join(current, entry.name);
        const link = entry.dir ? directoryLink(entry.name, path) : node('a', entry.name);
        if (entry.dir) {
          row.className = 'll-dir';
          action.append(directoryLink('打开', path));
        } else {
          link.href = dav(path);
          link.download = entry.name;
          const download = node('a', '下载');
          download.href = link.href;
          download.download = entry.name;
          action.append(download);
        }
        action.firstChild.setAttribute('aria-label', action.textContent + ' ' + entry.name);
        name.append(link);
        row.append(name, node('td', entry.dir ? '文件夹' : bytes(entry.size)), action);
        table.append(row);
      }
      body.replaceChildren(table);
    }

    function readListing(xml, path) {
      const doc = new DOMParser().parseFromString(xml, 'application/xml');
      const fields = (entry, key) => entry.getElementsByTagNameNS('DAV:', key);
      const prefix = decodeURIComponent(dav(path)) + '/';
      if (!fields(doc, 'multistatus').length) throw new Error('目录响应无效，请重新登录后再试');
      const items = [];
      for (const entry of fields(doc, 'response')) {
        const href = new URL(fields(entry, 'href')[0]?.textContent || '', location.origin);
        const decoded = decodeURIComponent(href.pathname).replace(/\/$/, '');
        if (href.origin !== location.origin || !decoded.startsWith(prefix)) continue;
        const name = decoded.slice(prefix.length);
        if (!valid(name)) continue;
        const prop = Array.from(fields(entry, 'propstat')).find(p => fields(p, 'status')[0]?.textContent.includes(' 200 '));
        if (!prop) continue;
        const dir = fields(prop, 'collection').length > 0;
        const size = Number(fields(prop, 'getcontentlength')[0]?.textContent || 0);
        items.push({name, dir, size});
      }
      return items.sort((a, b) => Number(b.dir) - Number(a.dir) || collator.compare(a.name, b.name));
    }
    function enable(allowed) {
      usable = allowed;
      el('upload').disabled = el('upload-folder').disabled = !allowed;
      el('destination').hidden = !allowed;
    }
    async function load() {
      listing?.abort();
      const controller = new AbortController();
      listing = controller;
      const path = current;
      const status = el('status');
      if (!usable) {
        status.textContent = '正在读取目录…';
        status.hidden = false;
        search.disabled = true;
        search.hidden = true;
        el('size').textContent = '';
        el('list').hidden = el('empty').hidden = el('more').hidden = true;
        body.replaceChildren();
      }
      el('refresh').disabled = true;
      try {
        if (!validPath(path)) throw new Error('目录路径无效');
        const res = await fetch(dav(path) + '/', {
          method: 'PROPFIND', credentials: 'same-origin', signal: controller.signal,
          headers: {...headers, Depth: '1', 'Content-Type': 'application/xml'},
          body: '<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getcontentlength/></d:prop></d:propfind>'
        });
        if (res.status !== 207) throw new Error(res.status === 404 ? '找不到这个目录' : '目录读取失败，请刷新重试');
        const xml = await res.text();
        if (controller !== listing) return;
        rows = readListing(xml, path);
        enable(true);
        showRows(visible);
      } catch (err) {
        if (controller !== listing) return;
        rows = [];
        enable(false);
        search.disabled = true;
        el('size').textContent = '';
        el('list').hidden = el('empty').hidden = el('more').hidden = true;
        status.hidden = false;
        status.replaceChildren(err.name === 'TypeError' ? '连接已中断' : err.message, button('重新加载', load));
        if (path) status.append(directoryLink('返回根目录', ''));
      } finally {
        if (controller === listing) el('refresh').disabled = false;
      }
    }
    function openPath() {
      current = new URLSearchParams(location.search).get('path') || '';
      search.value = subdir.value = '';
      visible = 100;
      enable(false);
      el('destination').open = false;
      el('destination').querySelector('summary').textContent = '上传到子目录';
      if (validPath(current)) breadcrumbs();
      else { el('breadcrumb').replaceChildren(); el('files').hidden = true; }
      load();
    }
    window.addEventListener('popstate', openPath);
    search.addEventListener('input', () => { if (usable) showRows(); });
    el('refresh').addEventListener('click', load);
    el('more').addEventListener('click', () => showRows(visible + 100));
    el('destination').addEventListener('toggle', e => {
      const value = subdir.value.trim();
      e.target.querySelector('summary').textContent = value && !e.target.open ? '子目录 /' + value : '上传到子目录';
    });

    // Only the pending job IDs live in this tab, keyed by account and library.
    // Names, destinations and ownership always come from the server on reload.
    const storageKey = 'labLibrary:pending:' + uid + ':' + library;
    const validID = id => typeof id === 'string' && /^[0-9a-f]{32}$/.test(id);
    const jobs = [];
    let sending = false, polling = false, timer, refreshTimer, paintTimer;
    const active = state => ['queued', 'sending', 'finishing'].includes(state);
    const waiting = state => ['ready', 'checking'].includes(state);
    function remember() {
      const ids = jobs.filter(job => validID(job.id) && (waiting(job.state) || ['conflict', 'failed', 'retrying'].includes(job.state))).map(job => job.id);
      try {
        if (ids.length) sessionStorage.setItem(storageKey, JSON.stringify(ids));
        else sessionStorage.removeItem(storageKey);
      } catch { /* Uploads also work when session storage is disabled. */ }
    }
    function restore() {
      try {
        const saved = JSON.parse(sessionStorage.getItem(storageKey) || '[]');
        for (const id of new Set(saved.filter(validID))) jobs.push({id, state:'checking', since:Date.now()});
      } catch { return; }
      if (jobs.length) { renderQueue(); poll(); }
    }
    function paint(job) {
      const row = job.row;
      if (!row) return;
      const name = node('span', join(job.path, job.name) || '读取发布进度…', 'll-name');
      const info = node('div', '', 'll-info');
      const state = node('span', '', 'll-state');
      const controls = node('div', '', 'll-control');
      row.dataset.state = job.state;
      info.append(name, state);
      if (job.state === 'sending') {
        const bar = node('progress');
        const sent = Math.min(job.size, job.index * (job.chunk || 0));
        state.textContent = bytes(sent) + ' / ' + bytes(job.size);
        bar.max = job.size;
        bar.value = sent;
        bar.setAttribute('aria-label', '上传 ' + job.name);
        info.append(bar);
      } else if (job.state === 'interrupted') {
        state.textContent = job.error;
        controls.append(button(job.id ? '继续上传' : '重新上传', () => {
          change(job, 'queued'); drain();
        }));
        controls.append(button('移除', () => {
          jobs.splice(jobs.indexOf(job), 1);
          row.remove();
          renderQueue();
        }));
      } else if (['conflict', 'failed'].includes(job.state)) {
        state.textContent = job.error || (job.state === 'conflict' ? '同名冲突，原件已保留' : '发布失败，文件已暂存');
        if (job.state === 'conflict') controls.append(button('换名发布', () => rename(job)));
        controls.append(button('重试', () => retry(job)));
      } else if (waiting(job.state)) {
        state.textContent = job.error || (job.state === 'ready' ? '已上传，等待发布' : '正在核对进度…');
        if (job.error || Date.now() - job.since > 120000) controls.append(button('刷新进度', poll));
      } else {
        state.textContent = {
          queued:'等待上传', finishing:'正在校验', published:'已发布', retrying:'正在重新提交…',
          invalid:job.error || '找不到这次上传，请重新选择文件'
        }[job.state];
      }
      row.replaceChildren(info, controls);
    }
    function rename(job) {
      const form = node('form', '', 'll-rename');
      const input = node('input');
      input.type = 'text';
      input.setAttribute('aria-label', '新文件名');
      input.autocomplete = 'off';
      input.value = job.name;
      input.required = true;
      const ok = node('button', '确认发布', 'primary');
      ok.type = 'submit';
      function cancel() { paint(job); job.row.querySelector('button')?.focus(); }
      form.append(input, ok, button('取消', cancel));
      form.addEventListener('submit', evt => {
        evt.preventDefault();
        const name = input.value.trim();
        if (!valid(name) || name === job.name || name.endsWith('.part')) {
          input.setCustomValidity('请输入不同的有效文件名，不含目录');
          input.reportValidity(); return;
        }
        retry(job, name);
      });
      input.addEventListener('input', () => input.setCustomValidity(''));
      input.addEventListener('keydown', evt => { if (evt.key === 'Escape' && !evt.isComposing) cancel(); });
      job.row.replaceChildren(form);
      input.focus();
      input.setSelectionRange(0, job.name.lastIndexOf('.') > 0 ? job.name.lastIndexOf('.') : job.name.length);
    }
    function renderQueue() {
      el('queue').hidden = !jobs.length;
      let published = 0, problems = 0, uploading = 0;
      for (const job of jobs) {
        if (!job.row) {
          job.row = node('div', '', 'lab-library-result');
          paint(job);
          el('results').append(job.row);
        }
        if (job.state === 'published') published++;
        if (['interrupted', 'invalid', 'conflict', 'failed'].includes(job.state)) problems++;
        if (active(job.state)) uploading++;
      }
      el('counts').textContent = [
        '已发布 ' + published + ' / ' + jobs.length,
        uploading ? uploading + ' 项上传中' : '', problems ? problems + ' 项需处理' : ''
      ].filter(Boolean).join(' · ');
      el('clear').hidden = !published;
      remember();
    }
    function change(job, state, message) {
      job.state = state;
      job.error = message;
      job.since = Date.now();
      paint(job);
      clearTimeout(paintTimer);
      paintTimer = setTimeout(renderQueue, 60);
      if (waiting(state)) {
        remember();
        if (!polling && !timer) timer = setTimeout(poll, 1500);
      }
    }
    el('clear').addEventListener('click', () => {
      for (let i = jobs.length - 1; i >= 0; i--) {
        if (jobs[i].state === 'published') jobs.splice(i, 1)[0].row.remove();
      }
      renderQueue();
    });
    async function request(path, data) {
      const binary = data instanceof Blob;
      const body = binary ? data : data ? new URLSearchParams(data) : undefined;
      let response;
      try {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), data ? 3600000 : 20000);
        try {
          const res = await fetch(OC.generateUrl('/apps/lab_library/api/' + path), {
            method: body ? 'POST' : 'GET', credentials: 'same-origin', signal: controller.signal, cache:'no-store',
            headers: binary ? {...headers, 'Content-Type': 'application/octet-stream'} : headers, body
          });
          const json = await res.json().catch(() => null);
          if (!res.ok || !json) {
            const denied = [401, 403, 412].includes(res.status);
            const message = denied ? '请重新登录或检查公共库权限' : json?.error || '服务暂时不可用';
            throw Object.assign(new Error(message), {code: res.status, transient:res.status >= 500 || res.status === 429});
          }
          response = json;
        } finally { clearTimeout(timeout); }
      } catch (err) {
        if (err.code && err.name === 'Error') throw err;
        throw Object.assign(new Error('连接中断，请检查网络'), {transient: true});
      }
      return response;
    }

    async function retry(job, name) {
      if (!['conflict', 'failed'].includes(job.state)) return;
      const old = job.state;
      change(job, 'retrying');
      try {
        const data = {job_id:job.id};
        if (name) Object.assign(data, {name, previous_name:job.name});
        const updated = await request('retry', data);
        if (name && updated.name !== name) throw new Error('请刷新进度');
        job.name = updated.name || job.name;
        change(job, 'ready');
      } catch (err) {
        if (err.code === 410 || err.code === 404) change(job, 'invalid', '暂存文件已过期，请重新上传');
        else if (err.code === 400) change(job, old, err.message);
        else change(job, 'checking');
      }
    }
    function reconcile(job, item) {
      if (!item || item.library !== library) return change(job, 'invalid');
      Object.assign(job, {name:item.name, path:item.path, size:item.size, error:''});
      if (item.status === 'uploading') {
        if (job.file) change(job, 'interrupted', '尚未完成校验，请继续上传');
        else change(job, 'invalid', '上次未完成上传，请重新选择文件');
        return;
      }
      job.file = null;
      if (['published', 'conflict', 'failed'].includes(item.status)) {
        change(job, item.status);
        if (item.status === 'published') {
          clearTimeout(refreshTimer);
          refreshTimer = setTimeout(load, 350);
        }
      } else if (item.status === 'ready') {
        job.state = 'ready';
        paint(job);
      } else {
        job.error = '正在等待发布结果';
        paint(job);
      }
    }
    async function poll() {
      if (polling) return;
      clearTimeout(timer); timer = null;
      polling = true;
      try {
        const pending = jobs.filter(job => waiting(job.state));
        for (let n = 0; n < pending.length; n += 40) {
          const batch = pending.slice(n, n + 40);
          try {
            const data = await request('status?ids=' + batch.map(job => job.id).join(','));
            const byID = new Map(data.items.map(item => [item.job_id, item]));
            for (const job of batch) reconcile(job, byID.get(job.id));
          } catch {
            for (const job of batch) {
              job.error = '暂时无法核对，稍后自动刷新';
              paint(job);
            }
          }
        }
      } finally {
        polling = false;
        renderQueue();
        const waitingJobs = jobs.filter(job => waiting(job.state));
        if (waitingJobs.length) {
          const recent = waitingJobs.some(job => !job.error && Date.now() - job.since < 120000);
          timer = setTimeout(poll, recent ? 3500 : 20000);
        }
      }
    }

    async function send(job) {
      change(job, 'sending');
      try {
        if (!job.id) {
          const data = await request('init', {library, path:job.path, name:job.name, size:job.size});
          if (!validID(data.job_id) || !Number.isSafeInteger(data.chunk_size) || data.chunk_size < 1) {
            throw new Error('无法开始上传，请刷新页面');
          }
          job.id = data.job_id;
          job.chunk = data.chunk_size;
          job.index = 0;
        }
        const count = Math.ceil(job.size / job.chunk);
        while (job.index < count) {
          const start = job.index * job.chunk;
          const part = job.file.slice(start, Math.min(start + job.chunk, job.size));
          for (let attempt = 0; ; attempt++) {
            try {
              // A repeat writes the same bytes at the same index. Never replay init or complete blindly.
              const ack = await request('chunk?job_id=' + job.id + '&index=' + job.index, part);
              if (ack.received !== job.index + 1 || ack.chunks !== count) throw new Error('分片进度异常，请重新上传');
              break;
            } catch (err) {
              if (!err.transient || attempt >= 2) throw err;
              await new Promise(resolve => setTimeout(resolve, 850 * (attempt + 1)));
            }
          }
          job.index++;
          paint(job);
        }
        change(job, 'finishing');
        const done = await request('complete', {job_id:job.id});
        if (done.status !== 'ready' || done.job_id !== job.id) throw new Error('正在核对上传结果');
        job.file = null;
        change(job, 'ready');
      } catch (err) {
        if ([404, 410, 422].includes(err.code)) {
          job.id = null;
          job.index = 0;
          change(job, 'interrupted', err.message);
        } else if (job.state === 'finishing' || (job.id && err.code === 409)) {
          change(job, 'checking');
        } else change(job, 'interrupted', err.transient && job.index > 0 ? '上传中断，已保留进度' : err.message);
      }
    }
    async function drain() {
      if (sending) return;
      sending = true;
      try {
        // One file at a time bounds memory. Publication proceeds independently.
        for (let next; (next = jobs.find(job => job.state === 'queued')); ) await send(next);
      } finally {
        sending = false;
        renderQueue();
      }
    }
    function enqueue(entries) {
      for (const entry of entries) jobs.push({...entry, state:'queued', index:0});
      renderQueue();
      drain();
    }
    function confirmFolder(entries, destination, skipped) {
      const dialog = node('dialog', '', 'll-confirm');
      dialog.setAttribute('aria-labelledby', 'll-confirm-title');
      const title = node('h3', '上传文件夹');
      title.id = 'll-confirm-title';
      const total = entries.reduce((sum, entry) => sum + entry.size, 0);
      const summary = node('p', entries.length + ' 个文件，共 ' + bytes(total) + '。上传后实验室成员可见。');
      const paths = node('ul');
      let start = 0;
      const more = button('显示更多文件', add);
      function add() {
        for (const entry of entries.slice(start, start + 100)) paths.append(node('li', join(entry.path, entry.name)));
        start += 100;
        more.hidden = entries.length <= start;
      }
      add();
      const actions = node('div', '', 'll-actions');
      const submit = button('确认上传', () => { dialog.close(); enqueue(entries); });
      submit.className = 'primary';
      actions.append(button('取消', () => dialog.close()), submit);
      dialog.append(title, node('strong', '/' + join(library, destination)), summary);
      if (skipped) dialog.append(node('p', skipped));
      dialog.append(paths, more, actions);
      dialog.addEventListener('close', () => dialog.remove(), {once:true});
      root.append(dialog);
      dialog.showModal();
    }
    function select(picker, folder) {
      let destination;
      el(folder ? 'upload-folder' : 'upload').addEventListener('click', () => {
        if (!usable) return;
        const extra = subdir.value.trim();
        if (!validPath(extra)) {
          error('请填写相对目录，例如 project/v1。目录名不能以点开头。');
          el('destination').open = true;
          subdir.focus();
          return;
        }
        error();
        destination = join(current, extra);
        picker.click();
      });
      picker.addEventListener('change', () => {
        const files = Array.from(picker.files);
        picker.value = '';
        if (!usable || !files.length) return;
        const base = destination ?? join(current, subdir.value.trim());
        destination = undefined;
        const entries = [];
        for (const file of files) {
          if (folder && !file.webkitRelativePath) continue;
          const pieces = (folder ? file.webkitRelativePath : file.name).split('/');
          const name = pieces.pop();
          const path = join(base, pieces.join('/'));
          if (!validPath(path) || name !== file.name || !valid(name) || name.endsWith('.part') || !name.trim() || !file.size) continue;
          entries.push({file, path, name, size:file.size});
        }
        const skipped = files.length - entries.length;
        const warning = skipped ? '已跳过 ' + skipped + ' 个隐藏、空白或路径无效的文件。' : '';
        if (folder && entries.length) confirmFolder(entries, join(base, files[0].webkitRelativePath.split('/')[0]), warning);
        else {
          error(warning);
          if (entries.length) enqueue(entries);
        }
      });
    }
    select(filePicker, false);
    if (supportsFolder) select(folderPicker, true);
    window.addEventListener('beforeunload', event => {
      if (jobs.some(job => active(job.state) || job.state === 'interrupted')) {
        event.preventDefault();
        event.returnValue = true;
      }
    });
    openPath();
    restore();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
})();
