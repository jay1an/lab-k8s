export function createDraft(
  { api, loadList, root, selectPaper, state },
  {
    PAPER_TEXT,
    RESEARCH_MATERIALS,
    CATEGORY_LABELS,
    buildReasons,
    categoryFiles,
    parseReasons,
    personText,
    specificReasonValid,
  },
  { markWizardConflict, tryReconcileOwn },
  { hydrateUploads, pendingUploads, submitBlocker },
  { markWizardDirty, renderWizard },
  { closeDialog },
) {
  function wizardFields(p) {
    if (!p)
      return {
        title: '',
        authors: state.profile?.named ? personText(state.profile, '').replace(/\s+(同学|老师)$/u, '') : '',
        publicationStatus: 'planned',
        advisorUid: state.advisors.length === 1 ? state.advisors[0].uid : '',
        year: String(new Date().getFullYear()),
        publishedAt: '',
        venue: '',
        doi: '',
        project: '',
        notes: '',
      };
    const parsed = parseReasons(p.missingReasons || []);
    return {
      title: p.title || '',
      authors: (p.authors || []).join('，'),
      publicationStatus: p.publicationStatus || 'planned',
      advisorUid: (p.advisor && p.advisor.uid) || '',
      year: String(p.year || (p.publishedAt ? p.publishedAt.slice(0, 4) : new Date().getFullYear())),
      publishedAt: (p.publishedAt || '').slice(0, 10),
      venue: p.venue || '',
      doi: p.doi || '',
      project: p.project || '',
      notes: p.notes || '',
      missingData: parsed.data,
      missingCode: parsed.code,
      otherReasons: parsed.others,
    };
  }

  function wizardPayload(w) {
    const authors = String(w.data.authors || '')
      .split(/[,，\n]+/)
      .map((x) => x.trim())
      .filter(Boolean);
    const year =
      Number(w.data.year) ||
      (w.data.publishedAt ? Number(String(w.data.publishedAt).slice(0, 4)) : new Date().getFullYear());
    return {
      title: String(w.data.title || '').trim(),
      authors,
      advisorUid: String(w.data.advisorUid || ''),
      publicationStatus: String(w.data.publicationStatus || 'planned'),
      year,
      publishedAt: String(w.data.publishedAt || '') || null,
      venue: String(w.data.venue || ''),
      doi: String(w.data.doi || ''),
      project: String(w.data.project || ''),
      notes: String(w.data.notes || ''),
      missingReasons: buildReasons(w),
    };
  }

  function readWizardForm(w) {
    const form = document.getElementById('lp-wizard-form');
    if (!(form instanceof HTMLFormElement)) return;
    for (const el of form.elements) {
      if (
        !(
          el instanceof HTMLInputElement ||
          el instanceof HTMLSelectElement ||
          el instanceof HTMLTextAreaElement
        )
      )
        continue;
      if (!el.name || el.type === 'file' || el.type === 'submit') continue;
      w.data[el.name] = el.value;
    }
  }

  function wizardUploadInfo(p) {
    const pending = p ? pendingUploads(p) : [];
    const active = pending.filter((u) => !['failed', 'needs-file'].includes(u.phase));
    const failed = pending.filter((u) => u.phase === 'failed');
    const needsFile = pending.filter((u) => u.phase === 'needs-file');
    return { pending, active, failed, needsFile };
  }

  function readMaterialsFields(w) {
    const d = document.getElementById('lp-missing-data');
    const c = document.getElementById('lp-missing-code');
    const beforeData = w.missingData || '',
      beforeCode = w.missingCode || '';
    if (d instanceof HTMLTextAreaElement || d instanceof HTMLInputElement) w.missingData = d.value;
    if (c instanceof HTMLTextAreaElement || c instanceof HTMLInputElement) w.missingCode = c.value;
    if ((d && w.missingData !== beforeData) || (c && w.missingCode !== beforeCode)) markWizardDirty(w);
  }

  function readCurrentWizardFields(w) {
    if (w.step === 1) readWizardForm(w);
    else if (w.step === 2) readMaterialsFields(w);
  }

  function basicProblem(data, advancing) {
    if (!data.title) return '请输入论文标题';
    if (advancing && !data.authors.length) return '请按署名顺序填写作者，用逗号分隔';
    if (
      advancing &&
      data.publicationStatus === 'published' &&
      !/^\d{4}-\d{2}-\d{2}$/.test(data.publishedAt || '')
    ) {
      return '已发表论文必须填写有效发表日期';
    }
    return '';
  }

  function nameProblem(paper) {
    if (state.profile?.named === false) return '请联系管理员补录你的姓名，重新登录网盘后再送审。';
    // A saved draft can still contain the old name after a correction.
    const current = state.advisors.find((a) => a.uid === paper.advisor?.uid);
    if (current?.named === false) return '导师姓名待补录。请联系管理员补录，等导师重新登录网盘后再送审。';
    return '';
  }

  function materialProblem(paper, w, submitting) {
    if (!paper) return '草稿尚未创建';
    const blocker = submitBlocker(paper);
    if (blocker) return blocker;
    if (!categoryFiles(paper, PAPER_TEXT).length) {
      w.target = PAPER_TEXT;
      return '请先上传论文正文。';
    }
    if (submitting && !paper.advisor?.uid) return '尚未绑定导师。请返回第一步选择导师，或联系管理员绑定。';
    for (const item of RESEARCH_MATERIALS) {
      if (!categoryFiles(paper, item.folder).length && !specificReasonValid(w[item.field])) {
        w.target = item.folder;
        w.reasonsOpen = true;
        w.invalidReason = item.id;
        return '请上传' + CATEGORY_LABELS[item.folder] + '，或填写未上传的具体原因。';
      }
    }
    return '';
  }

  function validationError(w, message) {
    w.error = message;
    renderWizard();
    const field = w.step === 2 && w.invalidReason ? document.getElementById(w.invalidReason) : null;
    w.invalidReason = '';
    if (field) {
      field.setAttribute('aria-invalid', 'true');
      field.setAttribute('aria-describedby', 'lp-wizard-error');
      field.focus({ preventScroll: true });
      field.scrollIntoView({ block: 'nearest' });
    } else {
      document.querySelector('#lab-papers-dialog .lp-wizard-error')?.scrollIntoView({ block: 'nearest' });
    }
  }

  // Never fetch a newer revision and silently apply an older form to it.
  // Only successful writes made by this editor can advance its revision.
  async function waitForFiles(w) {
    if (w.reconcilePromise) await w.reconcilePromise;
    else if (w.ownCount && !w.ownInFlight) await tryReconcileOwn(w);
    if (w.conflict || state.wizard !== w) return false;
    if (w.ownCount || w.ownInFlight) {
      w.busy = false;
      validationError(w, w.error || '仍在确认附件，请稍后重试。');
      return false;
    }
    if (w.paperId && (w.paperId !== state.detail?.id || w.version !== state.detail.version)) {
      markWizardConflict(w);
      return false;
    }
    return true;
  }

  function handleFailure(w, error, saving) {
    if (state.wizard !== w) return;
    if (error.status === 409 && error.code !== 'upload_incomplete') {
      markWizardConflict(w, error.message);
      return;
    }
    w.busy = false;
    if (saving) {
      w.saveState = 'failed';
      w.saveError = error.message;
    }
    validationError(w, error.message);
  }

  async function save(w, data, destination, exit) {
    const creating = !w.paperId;
    const url = creating ? '/papers' : '/papers/' + encodeURIComponent(w.paperId) + '/save';
    const body = creating ? data : { ...data, revision: w.revision };
    const saved = await api(url, { method: 'POST', body });
    if (
      !saved.id ||
      (!creating && (saved.id !== w.paperId || saved.version !== w.version)) ||
      !Number.isSafeInteger(saved.revision)
    ) {
      throw new Error('未能确认草稿版本，请重新打开论文。');
    }
    w.paperId = saved.id;
    w.revision = saved.revision;
    w.version = saved.version;
    state.detail = saved;
    if (creating) {
      state.scope = 'mine';
      hydrateUploads(saved);
    }
    w.step = destination;
    w.dirty = false;
    w.saveState = 'saved';
    w.busy = false;
    if (exit) closeDialog();
    if (destination === 3 && !exit) renderWizard();
    else await loadList();
  }

  async function persist({ destination = 0, exit = false }) {
    const w = state.wizard;
    if (!w || w.busy || w.conflict) return;
    readCurrentWizardFields(w);
    const data = wizardPayload(w);
    const problem = basicProblem(data, Boolean(destination));
    if (problem) return validationError(w, problem);
    if (w.step === 2 && wizardUploadInfo(state.detail).active.length) {
      return validationError(w, '附件仍在上传，完成后即可保存。');
    }
    w.busy = true;
    w.error = '';
    // Freeze the exact fields the user saved, including during attachment reconciliation.
    renderWizard();
    try {
      if (!(await waitForFiles(w))) return;
      if (destination === 3) {
        const issue = materialProblem(state.detail, w, false);
        if (issue) {
          w.busy = false;
          return validationError(w, issue);
        }
      }
      w.saveState = 'saving';
      w.saveError = '';
      renderWizard();
      await save(w, data, destination || w.step, exit);
    } catch (error) {
      handleFailure(w, error, true);
    }
  }

  function saveDraftNow(exit) {
    return persist({ exit });
  }
  function nextBasic() {
    return persist({ destination: 2 });
  }
  function nextMaterials() {
    return persist({ destination: 3 });
  }

  async function submitWizard() {
    const w = state.wizard;
    if (!w || w.busy || w.conflict || w.step !== 3) return;
    w.busy = true;
    w.error = '';
    renderWizard();
    try {
      if (!(await waitForFiles(w))) return;
      const issue = nameProblem(state.detail) || materialProblem(state.detail, w, true);
      if (issue) {
        w.busy = false;
        return validationError(w, issue);
      }
      await api('/papers/' + encodeURIComponent(w.paperId) + '/submit', {
        method: 'POST',
        body: { revision: w.revision },
      });
    } catch (error) {
      handleFailure(w, error, false);
      return;
    }
    closeDialog(true);
    state.scope = 'mine';
    await loadList();
    await selectPaper(w.paperId, true);
    root.scrollTo({ top: 0, behavior: 'auto' });
  }

  return {
    nameProblem,
    nextBasic,
    nextMaterials,
    readMaterialsFields,
    saveDraftNow,
    submitWizard,
    wizardFields,
    wizardUploadInfo,
  };
}
