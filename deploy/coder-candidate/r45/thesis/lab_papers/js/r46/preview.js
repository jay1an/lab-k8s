// Use Nextcloud's same-origin PDF.js page with the existing private download
// stream. No public link is created, even for an approved paper.
// Separate top-layer dialog so a student can read a file without closing
// the upload wizard, losing unsaved fields or resetting its scroll position.
export function previewPdf(h, configureReader, url, name) {
  const status = h('p', { class: 'lp-preview-status', role: 'status' }, '正在打开 PDF…');
  const body = h('div', { class: 'lp-preview-body' }, status);
  const close = h('button', { type: 'button', class: 'lp-dialog-close', 'aria-label': '关闭预览' }, '×');
  const dialog = h('dialog', { class: 'lp-dialog lp-preview', 'aria-label': '预览 ' + name },
    h('div', { class: 'lp-preview-head' },
      h('h2', { title: name }, name),
      h('a', { class: 'lp-btn lp-btn-small', href: url, download: name, rel: 'noopener' }, '下载'),
      close,
    ),
    body,
  );
  const host = h('div', { class: 'lp-dialog-host' }, dialog);
  const frame = h('iframe', { title: 'PDF 阅读器', referrerpolicy: 'no-referrer' });
  const listeners = new AbortController();
  const signal = listeners.signal;
  const timer = setTimeout(failed, 30000);
  function stop() {
    clearTimeout(timer);
    listeners.abort();
    frame.remove();
  }
  function failed() {
    if (signal.aborted) return;
    stop();
    status.textContent = '无法预览这份 PDF。请检查文件或刷新后重试。';
    status.hidden = false;
  }
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    stop();
    host.remove();
  }, { once: true });
  document.body.append(host);
  dialog.showModal();
  close.focus();

  // PDF.js asks its parent for worker and font locations before initialization.
  document.addEventListener('webviewerloaded', (event) => {
    const reader = frame.contentWindow;
    if (!reader || event.detail?.source !== reader) return;
    try {
      configureReader(reader);
      const app = reader.PDFViewerApplication;
      app.initializedPromise.then(() => {
        if (signal.aborted) return;
        app.eventBus.on('documenterror', failed);
        reader.addEventListener('keydown', (e) => {
          if (e.key === 'Escape' && !e.defaultPrevented) {
            e.preventDefault();
            dialog.close();
          }
        }, { signal });
        clearTimeout(timer);
        status.hidden = true;
      }).catch(failed);
    } catch {
      failed();
    }
  }, { signal });
  frame.addEventListener('load', () => {
    if (!frame.contentWindow?.PDFViewerApplication) failed();
  }, { signal });
  try {
    // A relative path is interpreted as a DAV filename, including its query.
    const file = new URL(url, location.href);
    const viewer = new URL(window.OC.generateUrl('/apps/files_pdfviewer/'), location.href);
    if (file.origin !== location.origin || viewer.origin !== location.origin) return failed();
    viewer.searchParams.set('file', file.href);
    frame.src = viewer.href;
    body.append(frame);
  } catch {
    failed();
  }
}
