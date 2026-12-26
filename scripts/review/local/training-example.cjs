// Check the actual download against a committed script, including rollback
// candidates built before the samples became part of the Runtime bundle.
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')

module.exports = function trainingExample(revision, script) {
  assert.match(revision, /^(HEAD|[0-9a-f]{40})$/)
  assert.ok(['train.py', 'train_ddp.py'].includes(script))
  const candidates = ['services/lab-runtime/internal/training/examples/', 'web/lab-portal/src/examples/']
    .map(dir => dir + script)
  const path = execFileSync('git', ['ls-tree', '--name-only', revision, '--', ...candidates],
    { encoding: 'utf8' }).trim()
  assert.ok(candidates.includes(path), 'expected exactly one training example in the release')
  return execFileSync('git', ['show', revision + ':' + path])
}
