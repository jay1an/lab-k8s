import assert from 'node:assert/strict';
import test from 'node:test';
import { createDecisions } from '../../js/r46/decisions.js';

const current = {
  id: 'paper',
  version: 2,
  revision: 12,
  viewer: 'me',
  state: 'review',
  actions: ['approve', 'return'],
};

function fixture(...replies) {
  const requests = [];
  const api = async (url, opts) => {
    requests.push({ url, ...opts });
    const next = replies.shift();
    if (next instanceof Error) throw next;
    return next;
  };
  return { requests, decide: createDecisions({ api, state: { profile: { uid: 'me' } } }) };
}

test('lost replies use the same operation receipt, including retry and finish', async () => {
  for (const [action, state, confirmed] of [
    ['approve', 'review', 'approve'],
    ['approve', 'failed', 'retry'],
    ['return', 'review', 'return'],
    ['finish', 'returned', 'finish'],
    ['withdraw', 'review', 'withdraw'],
    ['submit', 'draft', 'submit'],
  ]) {
    const { requests, decide } = fixture(Object.assign(new Error(), { status: 503 }), { confirmed });
    assert.equal(await decide({ ...current, state }, action), null);
    const [write, read] = requests;
    assert.equal(requests.length, 2);
    assert.match(write.operation, /^[0-9a-f]{32}$/);
    assert.equal(read.operation, write.operation);
    assert.equal(read.url, '/papers/paper');
    assert.equal(read.body, undefined);
    assert.equal(read.method ?? 'GET', 'GET');
    if (action === 'finish') {
      assert.equal(write.url, '/papers/paper/withdraw');
      assert.deepEqual(write.body, { intent: 'finish', version: 2, revision: 12 });
    }
  }
});

test('no replay after explicit refusal, changed paper, permissions, account or unrelated receipt', async () => {
  const refused = fixture(Object.assign(new Error('stale'), { status: 409 }));
  await assert.rejects(refused.decide(current, 'approve'), /stale/);
  assert.equal(refused.requests.length, 1);
  for (const change of [
    { id: 'other' },
    { version: 3 },
    { revision: 13 },
    { viewer: 'other' },
    { state: 'draft' },
    { actions: [] },
    { confirmed: 'return', id: undefined },
  ]) {
    const { decide, requests } = fixture(null, { ...current, ...change });
    await assert.rejects(decide(current, 'approve'), { status: 409 });
    assert.equal(requests.length, 2);
  }
});

test('offline checks stay read only until the original action can be confirmed', async () => {
  const { decide, requests } = fixture(new Error(), new Error(), new Error(), current);
  const failure = await decide(current, 'return', { reason: 'text' }).catch((error) => error);
  const again = await failure.check().catch((error) => error);
  await assert.rejects(again.check(), /仍是原状态/);
  assert.deepEqual(
    requests.map((request) => request.method || 'GET'),
    ['POST', 'GET', 'GET', 'GET'],
  );
  assert.equal(new Set(requests.map((request) => request.operation)).size, 1);
});
