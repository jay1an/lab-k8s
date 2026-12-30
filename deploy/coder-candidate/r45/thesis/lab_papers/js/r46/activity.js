// Wait for the other person only while the page is visible. Refresh from
// a compact list first so unchanged pages keep focus, scroll and disclosures.
function stamp(p) {
  return (
    p && JSON.stringify([p.id, p.version, p.revision, p.state, p.actions, p.receiptStatus, p.reviewIssue])
  );
}

export function createActivity(
  { api, root, state },
  { readPaperPages, h },
  { sequence, renderPage, hasAnyPendingUploads, hydrateUploads },
) {
  function sameViewer(response) {
    if (response?.viewer && response.viewer !== state.profile.uid) {
      // Another tab signed in as someone else. Do not leave a previous user's
      // text in a reusable form, even when the old page came from BFCache.
      state.wizard = null;
      state.profile = null;
      document.getElementById('lab-papers-dialog-host')?.remove();
      root.replaceChildren();
      window.location.reload();
      throw new Error('登录状态已变化');
    }
    if (!response?.viewer) {
      throw Object.assign(new Error('登录信息不完整'), { status: 401 });
    }
    return response;
  }

  function readList(scope, current, watch = '') {
    return readPaperPages(async (cursor) => {
      const params = new URLSearchParams({ scope, limit: '200' });
      if (cursor) params.set('cursor', cursor);
      if (watch) params.set('watch', watch);
      const data = await api('/papers?' + params, { timeout: watch ? 12000 : 0 });
      if (!current()) return null;
      return watch ? sameViewer(data) : data;
    });
  }

  function ready() {
    return (
      !document.hidden &&
      state.profile &&
      ['mine', 'review'].includes(state.scope) &&
      !state.loading &&
      !state.composing &&
      !state.wizard?.busy &&
      !state.wizard?.ownInFlight &&
      !state.wizard?.ownCount &&
      !hasAnyPendingUploads() &&
      !document.querySelector('#lab-papers-dialog[aria-busy="true"]')
    );
  }

  function editing() {
    return (
      state.dialogKind ||
      (root.contains(document.activeElement) && document.activeElement.matches('input, select, textarea'))
    );
  }

  function status(text) {
    const message = document.getElementById('lp-activity');
    if (message) message.textContent = text;
  }

  let running = false;
  let deferred = false;
  async function update() {
    if (running || !ready()) return;
    running = true;
    const { scope, detail, papers } = state;
    const before = stamp(detail);
    const turn = sequence();
    const current = () =>
      ready() &&
      sequence() === turn &&
      state.scope === scope &&
      state.papers === papers &&
      state.detail === detail &&
      stamp(state.detail) === before;
    try {
      const rows = await readList(scope, current, '1');
      if (!rows || !current()) return;
      status('');
      const selected = detail && rows.find((row) => row.id === detail.id);
      const changed = detail && stamp(selected) !== before;
      if (
        !changed &&
        !state.listStale &&
        rows.length === papers.length &&
        rows.every((row, index) => stamp(row) === stamp(papers[index]))
      )
        return;

      if (editing()) {
        // Keep locally entered text, including IME composition. A later write
        // must still refer to the original revision, even after this notice.
        deferred = true;
        const dialog = document.querySelector(
          '#lab-papers-dialog:is(.lp-wizard, .lp-decision) .lp-dialog-body',
        );
        if (
          changed &&
          dialog &&
          !dialog.querySelector('.lp-version-notice') &&
          !state.wizard?.checkSubmission &&
          (!state.wizard || state.wizard.paperId === detail.id)
        ) {
          dialog.prepend(
            h(
              'div',
              { class: 'lp-banner lp-banner-warn lp-version-notice', role: 'status' },
              '这篇论文有更新。当前输入已保留，请先核对最新状态。',
            ),
          );
        }
        return;
      }

      const safe = () => current() && !editing();
      const all = await readList(scope, safe, 'full');
      if (!all || !safe()) return;
      let next = detail;
      if (detail) {
        const match = all.find((item) => item.id === detail.id);
        if (!match) next = null;
        else if (stamp(match) !== before) {
          next = sameViewer(
            await api('/papers/' + encodeURIComponent(detail.id) + '?watch=full', { timeout: 12000 }),
          );
          if (stamp(next) !== stamp(match)) return;
        }
      }
      if (!safe()) return;
      state.papers = all;
      state.total = all.length;
      state.listStale = false;
      if (detail !== next) {
        state.detail = next;
        state.notice = next ? '' : '这篇论文已移出当前列表。';
        if (next) hydrateUploads(next);
      }
      renderPage();
    } catch (error) {
      if (current())
        status(
          [401, 403].includes(error.status)
            ? '请重新打开论文归档，确认登录状态。'
            : '暂时无法更新论文状态，网络恢复后将重新检查。',
        );
    } finally {
      running = false;
    }
  }

  let timer;
  function schedule() {
    clearTimeout(timer);
    if (!document.hidden) timer = setTimeout(update, 250);
  }

  function resume() {
    if (!deferred || editing()) return;
    deferred = false;
    schedule();
  }

  function start() {
    document.addEventListener('visibilitychange', schedule);
    window.addEventListener('focus', schedule);
    window.addEventListener('online', schedule);
    window.addEventListener('pageshow', (event) => {
      if (event.persisted) schedule();
    });
    root.addEventListener('focusout', () => {
      if (deferred) queueMicrotask(resume);
    });
    window.setInterval(() => {
      if (
        ready() &&
        (state.scope === 'review' ||
          state.listStale ||
          state.papers.some((p) => ['review', 'queued', 'failed'].includes(p.state)))
      )
        update();
    }, 20000);
  }

  return { readList, resume, start };
}
