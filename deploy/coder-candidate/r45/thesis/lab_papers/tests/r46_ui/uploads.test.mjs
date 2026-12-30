import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { setImmediate } from 'node:timers/promises';
import test from 'node:test';
import * as paper from '../../js/r46/paper.js';
import * as selection from '../../js/r46/selection.js';
import * as checksum from '../../js/r46/checksum.js';
import { childName, directoryPlan } from '../../js/r46/dav.js';
import { createJournal, fileInPaper } from '../../js/r46/journal.js';
import { createRevisions } from '../../js/r46/revisions.js';
import { createTransfers } from '../../js/r46/transfer.js';
import { createClassification } from '../../js/r46/classification.js';
import { createUploads } from '../../js/r46/uploads.js';

const target = '01-论文材料';
const path = target + '/data.csv';
const uploadId = '3'.repeat(32);
const bytes = 'abc123';
const digest = createHash('sha256').update(bytes).digest('hex');
const file = (name = 'data.csv', data = bytes) => new File([data], name);
const draft = (id = 'first', version = 1) => ({
  id,
  version,
  revision: 4,
  actions: ['save'],
  files: [],
  pendingUploads: [],
});
const record = {
  id: 'u123',
  paperId: 'first',
  version: 1,
  targetPath: path,
  size: 6,
  sha256: digest,
  uploadId,
};
const saved = { path, size: 6, sha256: digest, isDir: false };

class Memory {
  rows = new Map();
  get length() {
    return this.rows.size;
  }
  key(i) {
    return Array.from(this.rows.keys())[i];
  }
  getItem(k) {
    return this.rows.get(k) ?? null;
  }
  setItem(k, v) {
    this.rows.set(k, v);
  }
  removeItem(k) {
    this.rows.delete(k);
  }
}

function fixture(api, overrides = {}) {
  const store = new Memory();
  const errors = [];
  const state = { profile: { uid: 'student' }, detail: draft() };
  const page = {
    api,
    state,
    render() {},
    reportProgress() {},
    setError(error) {
      errors.push(error);
    },
    async refresh() {},
  };
  const journal = createJournal(page, () => store);
  const revisions = createRevisions(page, { renderWizard() {} }, { hydrateUploads() {} }, paper);
  const tasks = { ...createTransfers(page, paper, revisions, journal, checksum), ...overrides };
  const classification = createClassification(page, paper, {
    openDialog() { assert.fail('unexpected classification dialog'); }, closeDialog() {},
  });
  const uploads = createUploads(page, paper, revisions, journal, tasks, selection, classification);
  const send = (...files) => uploads.handleInput({ files }, false);
  const pending = () => uploads.pendingUploads(state.detail);
  return { uploads, revisions, pending, send, store, journal, state, errors };
}

test('a folder and repeated selections share two slots and release file references', async () => {
  let active = 0,
    high = 0;
  const completed = [];
  const f = fixture(null, {
    async transfer(item) {
      high = Math.max(++active, high);
      await setImmediate();
      completed.push(item);
      active--;
    },
  });
  const files = Array.from({ length: 41 }, (_, i) => file('part-' + i));
  const batch = f.send(...files, files[0]);
  const extra = f.send(file('last'));
  assert.equal(f.pending().length, 42);
  assert.ok(f.uploads.submitBlocker(f.state.detail));
  assert.equal(f.errors.length, 1);
  await Promise.all([batch, extra]);
  assert.equal(high, 2);
  assert.equal(completed.length, 42);
  assert.equal(new Set(completed.map((x) => x.targetPath)).size, 42);
  assert.ok(completed.every((x) => x.file === null));
  assert.equal(f.store.length, 0);
  assert.equal(f.uploads.hasAnyPendingUploads(), false);
  assert.equal(f.uploads.submitBlocker(f.state.detail), '');
});

test('retries re-register, use the server offset and recover a lost completion reply', async () => {
  const remote = draft();
  const offsets = [];
  let registrations = 0;
  const f = fixture(async (url, opts) => {
    if (!opts) return remote;
    if (url.endsWith('/init')) {
      assert.equal(opts.body.version, 1);
      return { uploadId, offset: registrations++ ? 3 : 0, chunkSize: 3 };
    }
    if (url.includes('/chunk?')) {
      offsets.push(Number(new URL(url, 'https://example.invalid').searchParams.get('offset')));
      if (offsets.length === 1) throw new Error('response lost');
      assert.equal(await opts.body.text(), '123');
      return { offset: 6 };
    }
    assert.ok(url.endsWith('/complete'));
    remote.files = [saved];
    throw new Error('connection closed');
  });
  await f.send(file());
  assert.equal(f.pending()[0].phase, 'failed');
  await f.uploads.retryUpload(f.pending()[0]);
  assert.deepEqual(offsets, [0, 3]);
  assert.equal(registrations, 2);
  assert.equal(f.pending().length, 0);
  assert.equal(f.store.length, 0);
});

test('non-advancing, missing and oversized offsets fail after a single chunk', async () => {
  for (const response of [{ offset: 0 }, { offset: 7 }, {}, null]) {
    let count = 0;
    const f = fixture(async (url, opts) => {
      if (!opts) return draft();
      if (url.endsWith('/init')) return { uploadId, offset: 0, chunkSize: 3 };
      if (++count > 1) throw new Error('loop');
      return response;
    });
    await f.send(file());
    assert.equal(f.pending()[0].phase, 'failed');
    assert.equal(count, 1);
    assert.equal(f.journal.recordsFor(f.state.detail)[0].uploadId, uploadId);
  }
});

test('a stale version and a locked paper do not register files', async () => {
  for (const current of [draft('first', 2), { ...draft(), actions: [] }]) {
    let writes = 0;
    const f = fixture(async (_, opts) => {
      if (opts) writes++;
      return current;
    });
    await f.send(file());
    assert.equal(f.pending()[0].phase, 'failed');
    assert.equal(writes, 0);
  }
});

test('finishing a previous paper cannot advance the new editor revision', async () => {
  const original = draft();
  const f = fixture(async (url, opts) => {
    if (!opts) return original;
    assert.ok(url.startsWith('/papers/first/'));
    if (url.endsWith('/init')) return { uploadId, offset: 6, chunkSize: 3 };
    assert.ok(url.endsWith('/complete'));
    return saved;
  });
  const running = f.send(file());
  f.state.detail = draft('second');
  f.state.wizard = { paperId: 'second', version: 1, revision: 1, ownCount: 0, ownInFlight: 0 };
  await running;
  assert.equal(f.state.wizard.revision, 1);
  assert.equal(f.state.wizard.ownCount, 0);
  assert.equal(f.state.detail.id, 'second');
  assert.equal(f.uploads.hasAnyPendingUploads(), false);
});

test('same name and size never prove a completed upload', () => {
  const matching = { ...draft(), files: [saved] };
  assert.ok(fileInPaper(matching, record));
  assert.ok(!fileInPaper(matching, { ...record, sha256: '' }));
  assert.ok(!fileInPaper(matching, { ...record, version: 2 }));
  assert.ok(!fileInPaper({ ...matching, files: [{ ...saved, sha256: '' }] }, record));
  assert.ok(!fileInPaper({ ...matching, files: [{ ...saved, isDir: true }] }, record));
});

test('server-only descriptor and old browser journal merge without exposing another account', async () => {
  const f = fixture();
  const key = 'lab_papers:r46:uploads:student';
  f.store.setItem(key, JSON.stringify([{ ...record, uploadId: null }]));
  f.store.setItem(key + ':corrupt', '{');
  f.state.detail.pendingUploads = [{ ...saved, uploadId, offset: 5 }];
  f.uploads.hydrateUploads(f.state.detail);
  f.uploads.hydrateUploads(f.state.detail);
  assert.equal(f.pending().length, 1);
  assert.equal(f.pending()[0].uploadId, uploadId);
  assert.equal(f.pending()[0].phase, 'needs-file');
  assert.equal(f.state.storageWarning, true);
  assert.equal(f.store.getItem(key), null);
  const peer = createJournal({ state: { profile: { uid: 'peer' } } }, () => f.store);
  assert.deepEqual(peer.recordsFor(f.state.detail), []);
  const independent = fixture();
  independent.uploads.hydrateUploads(f.state.detail);
  assert.equal(independent.pending()[0].targetPath, path);
  assert.equal(independent.pending()[0].uploadId, uploadId);
});

test('a directory read cannot drift into another category or hang on read failure', async () => {
  let callback;
  const folder = {
    isFile: false,
    name: 'a',
    createReader: () => ({
      readEntries(ok, fail) {
        callback = { ok, fail };
      },
    }),
  };
  const transfer = { items: [{ kind: 'file', webkitGetAsEntry: () => folder }] };
  let sends = 0;
  const f = fixture(null, {
    async transfer() {
      sends++;
    },
  });
  const first = f.uploads.handleDrop(transfer);
  const a = { isFile: true, file: (ok) => ok(file()) };
  callback.ok([a]);
  await setImmediate();
  f.state.wizard = { paperId: 'first', version: 1, target: '02-原始数据' };
  callback.ok([]);
  await first;
  assert.equal(sends, 0);
  assert.match(f.errors[0], /类别已切换/);
  const next = f.uploads.handleDrop(transfer);
  callback.fail(new Error('unreadable'));
  await next;
  assert.match(f.errors[1], /无法读取/);
});

test('only direct children in the selected DAV directory are listed', () => {
  const root = new URL('https://example.invalid/cloud/remote.php/dav/files/student/exp/');
  assert.equal(childName(root, root.href), null);
  assert.equal(childName(root, root.pathname + 'exp/'), 'exp');
  assert.equal(childName(root, root.pathname + '%E6%96%87%E6%A1%A3%20%231'), '文档 #1');
  assert.equal(childName(root, root.pathname + 'exp/nested'), null);
  assert.equal(childName(root, 'https://example.org' + root.pathname + 'file'), null);
  assert.equal(childName(root, null), null);
  assert.equal(childName(root, '../other/'), null);
});

test('stopping a folder scan or encountering the same collection twice never produces a partial plan', async () => {
  const folder = { fileId: 23, isDir: true, name: 'results', path: 'dir/results' };
  const file = { path: 'dir/results/metrics.log', fileId: 24 };
  const nested = { path: 'dir/results/repeated', fileId: 25, isDir: true };
  await assert.rejects(
    directoryPlan(
      folder,
      async () => [file, folder],
      () => true,
    ),
    /重复/,
  );
  let calls = 0;
  const plan = await directoryPlan(
    folder,
    async () => {
      calls++;
      return [file, nested];
    },
    () => calls < 1,
  );
  assert.deepEqual(plan, []);
  assert.equal(calls, 1);
  const only = await directoryPlan(
    folder,
    async () => [file],
    () => true,
  );
  assert.deepEqual(only, [{ ...file, relative: 'results/metrics.log' }]);
});

test('a decomposed browser filename resumes the server’s NFC upload without creating a duplicate', async () => {
  const name = 'résultat.csv';
  const sent = [];
  const f = fixture(null, { async transfer(item) { sent.push([item.targetPath, item.uploadId]); } });
  const item = { path: target + '/' + name, size: 6, sha256: digest, offset: 3, uploadId };
  f.state.detail.pendingUploads.push(item);
  f.uploads.hydrateUploads(f.state.detail);
  assert.equal(f.pending().length, 1);
  await f.send(file(name.normalize('NFD')));
  assert.deepEqual(sent, [[item.path, uploadId]]);
  assert.deepEqual(f.pending(), []);
});
