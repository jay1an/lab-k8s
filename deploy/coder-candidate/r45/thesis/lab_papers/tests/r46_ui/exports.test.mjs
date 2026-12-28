import assert from 'node:assert/strict';
import test from 'node:test';
import { setImmediate } from 'node:timers/promises';
import { createExports, selectionFor } from '../../js/r46/exports.js';
import { readPaperPages } from '../../js/r46/paper.js';

const paper = { id: 'a'.repeat(32), version: 2, revision: 7, state: 'archived' };
const other = { ...paper, id: 'b'.repeat(32), state: 'draft' };
const ref = { paperId: paper.id, version: 2, revision: 7 };
const id = '1'.repeat(32);

function admin(api) {
  const state = { selected: new Map() };
  const errors = [];
  const actions = createExports({
    state, api, apiBase: '/cloud/api/v2',
    render: () => {}, renderExport: () => {}, setError: (message) => errors.push(message),
  }, { h: (name, props, ...children) => ({ name, props, children }) });
  actions.toggleSelection(paper, true);
  return { state, errors, ...actions };
}

test('sheets match the visible list, selection binds to a version and bundles require archive evidence', () => {
  const none = new Map();
  const selected = new Map([[paper.id, ref]]);
  assert.deepEqual(selectionFor('files', [paper], none), [ref]);
  assert.deepEqual(selectionFor('audit', [paper, other], selected), [ref]);
  assert.throws(() => selectionFor('ledger', [], none), /当前筛选/);
  assert.throws(() => selectionFor('bundle', [paper], none), /勾选/);
  assert.throws(() => selectionFor('bundle', [other], selected), /当前列表/);
  for (const modified of [{ version: 3 }, { revision: 8 }])
    assert.throws(() => selectionFor('ledger', [{ ...paper, ...modified }], selected), /有更新/);
  assert.throws(() => selectionFor('bundle', [{ ...paper, state: 'queued' }], selected), /已归档/);
});

test('a delayed old POST or poll cannot replace the latest download', async () => {
  for (const phase of ['create', 'poll']) {
    const old = Promise.withResolvers();
    const page = admin((url, request) => {
      if (!request) return old.promise;
      if (request.body.type === 'bundle')
        return phase === 'create' ? old.promise : { id, state: 'running' };
      return { id: '2'.repeat(32), state: 'done', downloadUrl: 'https://invalid.example' };
    });
    const pending = page.startExport('bundle', [paper]);
    if (phase === 'poll') {
      await pending;
      page.resumeExport();
    }
    await page.startExport('ledger', [paper]);
    old.resolve({ id, state: 'done' });
    await pending;
    await setImmediate();
    assert.equal(page.state.exportJob.type, 'ledger');
    assert.equal(page.state.exportJob.downloadUrl, '/cloud/api/v2/exports/' + '2'.repeat(32) + '/download');
    page.stopExportPolling();
  }
});

test('an invalid choice does not cancel a started job, transient progress failure retries with GET only', async () => {
  const calls = [];
  const page = admin((url, request) => {
    calls.push(request?.method || 'GET');
    if (calls.length === 2) throw new Error('unavailable');
    return { id, state: calls.length === 1 ? 'running' : 'done' };
  });
  await page.startExport('bundle', [paper]);
  await page.startExport('bundle', []);
  assert.equal(page.errors.length, 1);
  assert.equal(page.state.exportJob.state, 'running');
  page.resumeExport();
  await setImmediate();
  assert.equal(page.state.exportJob.state, 'interrupted');
  page.resumeExport();
  await setImmediate();
  assert.equal(page.state.exportJob.state, 'done');
  assert.deepEqual(calls, ['POST', 'GET', 'GET']);
  page.stopExportPolling();
});

test('complete list beyond 50 pages, cancellation, and no silent truncation or duplicate on refresh', async () => {
  const all = await readPaperPages(async (cursor) => {
    const offset = Number(cursor);
    return {
      total: 5100,
      items: Array.from({ length: 100 }, (_, index) => ({ id: String(offset + index) })),
      nextCursor: offset < 5000 ? String(offset + 100) : null,
    };
  });
  assert.equal(all.length, 5100);
  assert.equal(all.at(-1).id, '5099');
  assert.deepEqual(await readPaperPages(() => ({ total: 0, items: [] })), []);
  assert.equal(await readPaperPages(() => null), null);
  for (const second of [
    { total: 2, items: [paper] },
    { total: 1, items: [other] },
    { total: 2, items: [] },
    { total: 2, items: [], nextCursor: 'one' },
  ]) {
    await assert.rejects(readPaperPages((c) => c ? second : { total: 2, items: [paper], nextCursor: 'one' }), /刷新/);
  }
});
