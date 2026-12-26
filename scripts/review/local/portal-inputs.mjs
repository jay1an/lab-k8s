// Check both sides of a handoff, even when the test itself runs from a Git archive.
import { strict as assert } from 'node:assert'
import { execFileSync, spawnSync } from 'node:child_process'
import { appendFileSync, copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, matchesGlob, resolve } from 'node:path'
import { portalInputs, portalIsDirty } from '../../../web/lab-portal/scripts/build-inputs.mjs'

const root = resolve(import.meta.dirname, '../../..')
const app = 'web/lab-portal'
const deploy = 'deploy/lab-portal-candidate'
const shared = portalInputs(root).filter(path => path !== app && path !== deploy)
const dockerfile = readFileSync(join(root, deploy, 'Dockerfile'), 'utf8')
const allow = readFileSync(join(root, deploy, 'Dockerfile.dockerignore'), 'utf8')
  .split('\n').filter(line => line.startsWith('!')).map(line => line.slice(1))
for (const path of shared) {
  assert(allow.some(pattern => matchesGlob(path, pattern)), 'Container build context missing ' + path)
  assert(dockerfile.includes(path) || path.startsWith('contracts/') && dockerfile.includes('COPY contracts/ '),
    'Missing container build input ' + path)
}

const cwd = mkdtempSync(join(tmpdir(), 'portal-inputs-'))
const env = {
  HOME: cwd, PATH: process.env.PATH, GIT_CONFIG_NOSYSTEM: '1', VITE_PORTAL_ENV: 'production',
  VITE_CODER_ACCESS_URL: 'https://coder.local.invalid', VITE_CODER_APP_HOSTNAME: '*.apps.local.invalid',
}
const git = (...args) => execFileSync('git', args, { cwd, env })
const build = () => {
  execFileSync(process.execPath, [app + '/scripts/write-build-metadata.mjs'], { cwd, env })
  return JSON.parse(readFileSync(join(cwd, app, 'dist/build-metadata.json'), 'utf8'))
}
const release = () => spawnSync(process.execPath, [deploy + '/scripts/package-release.mjs'],
  { cwd, env, encoding: 'utf8' })
try {
  for (const path of [
    ...shared, ...['package.json', 'package-lock.json', 'vite.config.ts', 'shared-inputs.json',
      'scripts/build-inputs.mjs', 'scripts/write-build-metadata.mjs', 'scripts/check-production-bundle.mjs'
    ].map(file => app + '/' + file), deploy + '/Dockerfile', deploy + '/nginx.conf', deploy + '/scripts/package-release.mjs',
  ]) {
    mkdirSync(dirname(join(cwd, path)), { recursive: true })
    copyFileSync(join(root, path), join(cwd, path))
  }
  writeFileSync(join(cwd, '.gitignore'), 'web/lab-portal/dist/\ntarget/\n')
  git('init', '-q')
  git('add', '.')
  git('-c', 'user.email=test@local.invalid', '-c', 'user.name=Test', 'commit', '-qm', 'fixture')
  mkdirSync(join(cwd, app, 'dist'))
  copyFileSync(join(root, app, 'index.html'), join(cwd, app, 'dist/index.html'))
  writeFileSync(join(cwd, 'unrelated-file'), 'unrelated')
  assert.equal(build().dirty, false)
  const clean = release()
  assert.equal(clean.status, 0, clean.stderr)
  for (const path of shared) {
    appendFileSync(join(cwd, path), '\n')
    assert(portalIsDirty(cwd), 'unreported shared input ' + path)
    copyFileSync(join(root, path), join(cwd, path))
  }
  const changed = shared.find(file => file.endsWith('workspace_templates.json'))
  appendFileSync(join(cwd, changed), '\n')
  assert.match(release().stderr, /未提交/)
  assert.equal(build().dirty, true)
  copyFileSync(join(root, changed), join(cwd, changed))
  assert.match(release().stderr, /未提交/)
  console.log('PASS shared inputs at build and package time', shared.length)
} finally {
  rmSync(cwd, { recursive: true, force: true })
}
