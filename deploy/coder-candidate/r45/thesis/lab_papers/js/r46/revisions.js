export function createRevisions(
  { api, refresh, render, state },
  { renderWizard },
  { hydrateUploads },
  { TEMPLATE_FOLDERS },
) {
  function wizardForPaper(p) {
    const w = state.wizard;
    return w && p && w.paperId === p.id && (w.version || 1) === (p.version || 1) ? w : null;
  }

  function markWizardConflict(w, serverMessage) {
    if (!w) return;
    w.busy = false;
    w.error = '';
    w.conflict = { revision: w.revision, version: w.version || 1, serverMessage: serverMessage || '' };
    if (state.wizard === w) renderWizard();
  }

  function beginOwnMutation(w) {
    if (w) w.ownInFlight = (w.ownInFlight || 0) + 1;
  }

  function tryReconcileOwn(w) {
    if (!w || !w.paperId || w.conflict) return Promise.resolve();
    if (w.ownInFlight > 0) return Promise.resolve();
    if (!w.ownCount) return Promise.resolve();
    if (w.reconcilePromise) return w.reconcilePromise;
    w.reconcilePromise = (async () => {
      let attempts = 0;
      try {
        while (w.ownCount > 0 && attempts < 12) {
          if (w.ownInFlight > 0) return;
          attempts += 1;
          const detail = await api('/papers/' + w.paperId);
          if (w.ownInFlight > 0) return;
          if ((detail.version || 1) !== (w.version || 1)) {
            markWizardConflict(w);
            return;
          }
          const expected = Number(w.revision || 0) + w.ownCount;
          if (Number(detail.revision) === expected) {
            w.revision = Number(detail.revision);
            w.ownCount = 0;
            if (
              state.detail?.id === detail.id &&
              state.detail.version === detail.version &&
              detail.revision >= state.detail.revision
            )
              state.detail = detail;
            hydrateUploads(detail);
            if (state.wizard === w) render();
            return;
          }
          if (Number(detail.revision) < expected) continue;
          markWizardConflict(w);
          return;
        }
        if (w.ownCount > 0) markWizardConflict(w);
      } catch (e) {
        w.error = '无法确认本次附件操作的版本：' + e.message;
        if (state.wizard === w && state.dialogKind === 'wizard') renderWizard();
      } finally {
        w.reconcilePromise = null;
      }
    })();
    return w.reconcilePromise;
  }

  function endOwnMutation(w, success) {
    if (!w) return Promise.resolve();
    w.ownInFlight = Math.max(0, (w.ownInFlight || 0) - 1);
    if (success) w.ownCount = (w.ownCount || 0) + 1;
    return tryReconcileOwn(w);
  }

  async function runOwnFileMutation(p, operation) {
    const w = wizardForPaper(p);
    beginOwnMutation(w);
    let success = false;
    try {
      const result = await operation();
      success = true;
      return result;
    } finally {
      if (w) await endOwnMutation(w, success);
      else if (success && state.detail?.id === p.id && state.detail.version === p.version) await refresh();
    }
  }

  // File pickers, local uploads and folder creation share one destination per draft.
  function uploadTarget(p) {
    return wizardForPaper(p)?.target || TEMPLATE_FOLDERS[0];
  }

  return { markWizardConflict, runOwnFileMutation, tryReconcileOwn, uploadTarget, wizardForPaper };
}
