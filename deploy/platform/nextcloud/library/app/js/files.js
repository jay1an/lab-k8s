(function () {
  'use strict';
  function target() {
    if (!window.OC || !location.pathname.includes('/apps/files')) return null;
    const dir = new URLSearchParams(location.search).get('dir') || '';
    const parts = dir.split('/').filter(Boolean);
    if (parts.length === 0) return null;
    const library = parts[0];
    if (library !== 'datasets' && library !== 'models') return null;
    const sub = parts.slice(1).join('/');
    return {library, sub, href: OC.generateUrl('/apps/lab_library/' + library) + (sub ? '?path=' + encodeURIComponent(sub) : '')};
  }
  let last = '';
  function inject() {
    if (!document.body || !window.OC) return;
    if (location.href === last) return;
    last = location.href;
    const wanted = target();
    const existing = document.getElementById('lab-library-files-link');
    if (!wanted) {
      if (existing) existing.remove();
      return;
    }
    if (!existing) {
      const link = document.createElement('a');
      link.id = 'lab-library-files-link';
      link.className = 'button primary';
      link.textContent = '上传资料';
      Object.assign(link.style, {position:'fixed',right:'max(20px, env(safe-area-inset-right))',
        bottom:'max(20px, env(safe-area-inset-bottom))',zIndex:'100',minHeight:'42px',display:'inline-flex',
        alignItems:'center',gap:'7px',borderRadius:'100px',padding:'8px 18px',boxShadow:'0 2px 8px rgb(0 0 0 / .13)'});
      document.body.appendChild(link);
    }
    const link = document.getElementById('lab-library-files-link');
    if (link.getAttribute('href') !== wanted.href) link.setAttribute('href', wanted.href);
    link.dataset.library = wanted.library;
    link.dataset.path = wanted.sub;
  }
  function wrapHistory() {
    for (const name of ['pushState', 'replaceState']) {
      const original = history[name];
      if (typeof original !== 'function' || original.__labLibraryWrapped) continue;
      const wrapped = function () { const result = original.apply(this, arguments); queueMicrotask(inject); return result; };
      wrapped.__labLibraryWrapped = true;
      history[name] = wrapped;
    }
  }
  wrapHistory();
  window.addEventListener('popstate', inject);
  window.addEventListener('hashchange', inject);
  window.addEventListener('pageshow', inject);
  document.addEventListener('DOMContentLoaded', inject);
  inject();
})();
