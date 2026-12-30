// A failed connection can mean either that the write never arrived or that
// only its response was lost. Never retry a write from a recovery callback.
function operationId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, '0'),
  ).join('');
}

function changed() {
  return Object.assign(new Error('论文状态或权限已变化，请重新核对。'), { status: 409 });
}

export function createDecisions({ api, state }) {
  async function decide(paper, action, fields = {}) {
    const { id, revision, version, state: workflow } = paper;
    const viewer = state.profile.uid;
    const operation = operationId();
    const url = '/papers/' + encodeURIComponent(id);
    const expected = action === 'approve' && workflow === 'failed' ? 'retry' : action;
    const finish = action === 'finish';
    const body = finish ? { revision, version, intent: 'finish' } : { ...fields, revision };

    // Captures only identifiers and the original revision. A teacher whose
    // return succeeded is no longer allowed to read the student's draft.
    async function check() {
      let current;
      try {
        current = await api(url, { operation, timeout: 10000 });
      } catch (error) {
        if ([401, 403, 404].includes(error.status)) throw changed();
        throw Object.assign(new Error('暂时无法确认结果。请在网络恢复后重新核对。'), { check });
      }
      if (current?.confirmed === expected) return null;
      if (
        current?.id !== id ||
        current.viewer !== viewer ||
        current.revision !== revision ||
        current.version !== version ||
        current.state !== workflow ||
        !current.actions?.includes(action)
      )
        throw changed();
      throw new Error('已核对，论文仍是原状态。请确认后再试一次。');
    }

    try {
      const result = await api(url + '/' + (finish ? 'withdraw' : action), {
        method: 'POST',
        operation,
        body,
        timeout: 60000,
      });
      if (result?.id === id && Number.isSafeInteger(result.revision)) return result;
    } catch (error) {
      if (error.status >= 400 && error.status < 500 && error.status !== 408) throw error;
    }
    return check();
  }

  return decide;
}
