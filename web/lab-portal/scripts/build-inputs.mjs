import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// Both the build and the later package step must see the same source tree.
export function portalInputs(root) {
  const read = path => JSON.parse(readFileSync(join(root, path), 'utf8'))
  const app = 'web/lab-portal'
  const registry = 'contracts/portal-apis.json'
  return [app, 'deploy/lab-portal-candidate', ...read(app + '/shared-inputs.json'), registry,
    ...Object.values(read(registry)).map(({ document }) => 'contracts/' + document)]
}

export function portalIsDirty(root) {
  return execFileSync('git', ['status', '--porcelain', '--', ...portalInputs(root)], {
    cwd: root, encoding: 'utf8',
  }).trim() !== ''
}
