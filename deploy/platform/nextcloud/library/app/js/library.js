(function () {
  'use strict';
  function init() {
    const root = document.getElementById('lab-library-app');
    if (!root || !window.OC) return;
    const library = root.dataset.library;
    const allowed = root.dataset.allowed === '1';
    const uid = OC.getCurrentUser().uid;
    const token = (document.head && document.head.dataset && document.head.dataset.requesttoken) || OC.requestToken || '';
    const listBody = root.querySelector('#lab-library-list tbody');
    const crumbs = root.querySelector('#lab-library-breadcrumb');
    const status = root.querySelector('#lab-library-status');
    const results = root.querySelector('#lab-library-results');
    const subdir = root.querySelector('#lab-library-subdir');
    const uploadButton = root.querySelector('#lab-library-upload');
    const fileInput = root.querySelector('#lab-library-file');
    let current = '';
    try {
      const initialPath = new URLSearchParams(location.search).get('path') || '';
      current = initialPath.split('/').filter((p) => p && p !== '.' && p !== '..').join('/');
    } catch (e) { current = ''; }
    let busy = false;
    const api = (path) => OC.generateUrl('/apps/lab_library/api/' + path);
    const davBase = () => '/remote.php/dav/files/' + encodeURIComponent(uid) + '/' + library + '/' + current.split('/').filter(Boolean).map(encodeURIComponent).join('/') + (current ? '/' : '');
    function msg(text, error) { status.textContent = text; status.className = 'lab-library-status' + (error ? ' error' : ''); }
    function setProgress(ratio) {
      let bar = status.querySelector('.lab-library-progress');
      if (!bar) { bar = document.createElement('div'); bar.className = 'lab-library-progress'; bar.innerHTML = '<span></span>'; status.appendChild(bar); }
      bar.firstChild.style.width = Math.round(Math.max(0, Math.min(1, ratio)) * 100) + '%';
    }
    async function apiPost(path, params) {
      const body = new URLSearchParams();
      Object.keys(params || {}).forEach((key) => body.set(key, params[key]));
      const res = await fetch(api(path), {method: 'POST', credentials: 'same-origin', headers: {'requesttoken': token, 'X-Requested-With': 'XMLHttpRequest'}, body});
      let data = {}; try { data = await res.json(); } catch (e) {}
      if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
      return data;
    }
    async function statusOf(id) {
      const res = await fetch(api('status?job_id=' + encodeURIComponent(id)), {credentials: 'same-origin', headers: {'requesttoken': token, 'X-Requested-With': 'XMLHttpRequest'}});
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
      return data;
    }
    async function load() {
      listBody.textContent = '';
      crumbs.textContent = '';
      const rootLink = document.createElement('a'); rootLink.href = '#'; rootLink.textContent = library === 'datasets' ? '公共数据集' : '公共模型';
      rootLink.addEventListener('click', (e) => { e.preventDefault(); current = ''; load(); }); crumbs.appendChild(rootLink);
      current.split('/').filter(Boolean).forEach((part, index, parts) => {
        crumbs.appendChild(document.createTextNode(' / '));
        const a = document.createElement('a'); a.href = '#'; a.textContent = part;
        a.addEventListener('click', (e) => { e.preventDefault(); current = parts.slice(0, index + 1).join('/'); load(); }); crumbs.appendChild(a);
      });
      const res = await fetch(davBase(), {method: 'PROPFIND', credentials: 'same-origin', headers: {'Depth': '1', 'Content-Type': 'application/xml', 'requesttoken': token, 'X-Requested-With': 'XMLHttpRequest'}, body: '<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getcontentlength/></d:prop></d:propfind>'});
      if (!res.ok) throw new Error('目录读取失败 HTTP ' + res.status);
      const xml = new DOMParser().parseFromString(await res.text(), 'application/xml');
      const currentHref = decodeURIComponent(new URL(davBase(), location.origin).pathname).replace(/\/$/, '');
      [...xml.getElementsByTagNameNS('DAV:', 'response')].forEach((node) => {
        const href = node.getElementsByTagNameNS('DAV:', 'href')[0]?.textContent || '';
        const decoded = decodeURIComponent(new URL(href, location.origin).pathname).replace(/\/$/, '');
        if (decoded === currentHref) return;
        const baseName = decoded.split('/').filter(Boolean).length ? decoded.split('/').filter(Boolean).slice(-1)[0] : '';
        if (!baseName) return;
        const isDir = !!node.getElementsByTagNameNS('DAV:', 'collection').length;
        const size = node.getElementsByTagNameNS('DAV:', 'getcontentlength')[0]?.textContent || '';
        const tr = document.createElement('tr');
        const nameTd = document.createElement('td'); const nameLink = document.createElement('a'); nameLink.textContent = baseName; nameLink.href = '#';
        if (isDir) nameLink.addEventListener('click', (e) => { e.preventDefault(); current = current ? current + '/' + baseName : baseName; load(); });
        else { nameLink.href = davBase() + encodeURIComponent(baseName) + '?download=1'; nameLink.setAttribute('download', baseName); }
        nameTd.appendChild(nameLink); tr.appendChild(nameTd);
        const typeTd = document.createElement('td'); typeTd.textContent = isDir ? '目录' : (size ? size + ' 字节' : '文件'); tr.appendChild(typeTd);
        const actionTd = document.createElement('td'); if (!isDir) { const a = document.createElement('a'); a.href = nameLink.href; a.setAttribute('download', baseName); a.textContent = '下载'; actionTd.appendChild(a); } tr.appendChild(actionTd);
        listBody.appendChild(tr);
      });
      msg('');
    }
    function targetPath(fileName) {
      const extra = (subdir.value || '').trim().replace(/^\/+|\/+$/g, '');
      const pieces = [current, extra, fileName].filter(Boolean);
      return pieces.join('/');
    }
    function attachRetry(div, jobId, fileName) {
      const retry = document.createElement('button');
      retry.textContent = '重试'; retry.type = 'button';
      retry.addEventListener('click', async () => {
        retry.disabled = true;
        try {
          await apiPost('retry', {job_id: jobId});
          msg('重试中，等待发布结果', false);
          for (let n = 0; n < 120; n++) {
            await new Promise((resolve) => setTimeout(resolve, 1000));
            const st = await statusOf(jobId);
            if (['published', 'conflict', 'failed'].includes(st.status)) {
              div.textContent = (st.status === 'published' ? '已发布：' : st.status === 'conflict' ? '同名冲突，未发布：' : '发布失败：') + fileName + (st.message ? '（' + st.message + '）' : '');
              if (st.status !== 'published') attachRetry(div, jobId, fileName);
              msg(st.status === 'published' ? '上传并发布成功' : '上传未完成，请查看结果', st.status !== 'published');
              if (st.status === 'published') await load();
              return;
            }
          }
          msg('重试状态超时，请稍后再次重试', true);
        } catch (e) { msg(e.message || '重试失败', true); retry.disabled = false; }
      });
      div.appendChild(retry);
    }
    async function upload(file) {
      const pathParts = targetPath(file.name).split('/');
      const name = pathParts.pop();
      const path = pathParts.join('/');
      const init = await apiPost('init', {library, path, name, size: file.size});
      const chunkSize = init.chunk_size;
      const total = Math.ceil(file.size / chunkSize);
      for (let index = 0; index < total; index++) {
        const start = index * chunkSize;
        const blob = file.slice(start, Math.min(file.size, start + chunkSize));
        const res = await fetch(api('chunk?job_id=' + encodeURIComponent(init.job_id) + '&index=' + index), {method: 'POST', credentials: 'same-origin', headers: {'requesttoken': token, 'Content-Type': 'application/octet-stream'}, body: blob});
        let data = {}; try { data = await res.json(); } catch (e) {}
        if (!res.ok) throw new Error(data.error || ('分片上传失败 HTTP ' + res.status));
        setProgress((index + 1) / total);
      }
      let done = await apiPost('complete', {job_id: init.job_id});
      let last = 'ready';
      for (let n = 0; n < 120 && ['ready', 'uploading'].includes(last); n++) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        const st = await statusOf(init.job_id);
        last = st.status;
        if (['published', 'conflict', 'failed'].includes(last)) {
          const text = last === 'published' ? '已发布：' + file.name : (last === 'conflict' ? '同名冲突，未发布：' + file.name : '发布失败：' + file.name);
          const div = document.createElement('div'); div.className = 'lab-library-result'; div.textContent = text + (st.message ? '（' + st.message + '）' : '');
          if (last !== 'published') attachRetry(div, init.job_id, file.name);
          results.prepend(div);
          msg(last === 'published' ? '上传并发布成功' : '上传未完成，请查看结果', last !== 'published');
          return;
        }
      }
      throw new Error('发布状态超时，请稍后在结果中重试');
    }
    uploadButton.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', async () => {
      if (busy || !allowed) return;
      busy = true; uploadButton.disabled = true;
      try {
        for (const file of fileInput.files) {
          msg('正在上传：' + file.name, false); setProgress(0);
          await upload(file);
        }
        await load();
      } catch (e) { msg(e.message || '上传失败', true); }
      finally { busy = false; uploadButton.disabled = false; fileInput.value = ''; }
    });
    if (!allowed) msg('当前账号没有公共库权限', true);
    load().catch((e) => msg(e.message, true));
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
