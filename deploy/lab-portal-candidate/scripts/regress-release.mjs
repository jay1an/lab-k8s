#!/usr/bin/env node
// 真实脚本级回归：临时 Git 夹具验证 provenance/dirty/旧 metadata 拒绝，以及
// validate-candidate 在缺 kubectl/渲染失败/空输出时失败关闭、真实 kustomize 成功。
// 只使用临时目录与用户态工具，不需要 root/集群。
import { execFileSync, spawnSync } from 'node:child_process'
import { chmodSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const repo = resolve(here, '../../..')
const node = process.execPath
let failures = 0

function ok(name, condition, detail = '') {
  console.log(`${condition ? 'PASS' : 'FAIL'}  ${name}${detail ? ' — ' + detail : ''}`)
  if (!condition) failures += 1
}

function run(command, args, options = {}) {
  return spawnSync(command, args, { encoding: 'utf8', ...options })
}

function git(cwd, ...args) {
  return execFileSync('git', args, { cwd, encoding: 'utf8' }).trim()
}

// ---------- 1. 临时 Git 夹具 ----------
const tmp = mkdtempSync(join(tmpdir(), 'lab-portal-provenance-'))
try {
  const portal = join(tmp, 'web/lab-portal')
  const deploy = join(tmp, 'deploy/lab-portal-candidate')
  mkdirSync(join(portal, 'scripts'), { recursive: true })
  mkdirSync(join(portal, 'src'), { recursive: true })
  mkdirSync(join(portal, 'dist'), { recursive: true })
  mkdirSync(join(deploy, 'scripts'), { recursive: true })
  cpSync(join(here, 'package-release.mjs'), join(deploy, 'scripts/package-release.mjs'))
  cpSync(join(repo, 'web/lab-portal/scripts/write-build-metadata.mjs'), join(portal, 'scripts/write-build-metadata.mjs'))
  writeFileSync(join(portal, 'scripts/check-production-bundle.mjs'), "console.log('stub production bundle check');\n")
  writeFileSync(join(portal, '.gitignore'), 'dist/\ntarget/\n')
  writeFileSync(join(portal, 'package.json'), JSON.stringify({ name: 'fixture', version: '0.0.0' }, null, 2))
  writeFileSync(join(portal, 'package-lock.json'), '{}\n')
  writeFileSync(join(portal, 'vite.config.ts'), 'export default {}\n')
  writeFileSync(join(portal, 'src/App.tsx'), 'export const App = 1\n')
  writeFileSync(join(portal, 'dist/index.html'), '<!doctype html><title>fixture</title>\n')
  writeFileSync(join(deploy, 'nginx.conf'), 'server { listen 8080; }\n')
  writeFileSync(join(deploy, 'Dockerfile'), 'FROM scratch\n')
  mkdirSync(join(tmp, 'deploy/lab-portal-candidate/k8s'), { recursive: true })
  for (const file of ['namespace.yaml', 'deployment.yaml', 'service.yaml', 'networkpolicy.yaml', 'kustomization.yaml']) {
    cpSync(join(repo, 'deploy/lab-portal-candidate/k8s', file), join(deploy, 'k8s', file))
  }

  git(tmp, 'init', '-q')
  git(tmp, 'config', 'user.email', 'fixture@lab.invalid')
  git(tmp, 'config', 'user.name', 'fixture')
  git(tmp, 'add', '.')
  git(tmp, 'commit', '-q', '-m', 'fixture')
  const head = git(tmp, 'rev-parse', 'HEAD')

  const buildMeta = () =>
    run(node, [join(portal, 'scripts/write-build-metadata.mjs')], {
      cwd: portal,
      env: {
        ...process.env,
        VITE_PORTAL_ENV: 'production',
        VITE_ALLOW_FIXTURE: 'false',
        VITE_CODER_ACCESS_URL: 'https://coder-candidate.lab.internal',
        VITE_CODER_APP_HOSTNAME: '*.apps.coder-candidate.lab.internal',
      },
    })
  const pack = (env = {}) =>
    run(node, [join(deploy, 'scripts/package-release.mjs')], {
      cwd: tmp,
      env: {
        ...process.env,
        VITE_CODER_ACCESS_URL: 'https://coder-candidate.lab.internal',
        VITE_CODER_APP_HOSTNAME: '*.apps.coder-candidate.lab.internal',
        ...env,
      },
    })
  const meta = () => JSON.parse(readFileSync(join(portal, 'dist/build-metadata.json'), 'utf8'))

  let result = buildMeta()
  ok('clean build writes metadata', result.status === 0, result.stderr.trim())
  ok('clean metadata verified/not dirty', meta().dirty === false && meta().source_verified === true && meta().source_ref === head)

  writeFileSync(join(portal, 'src/App.tsx'), 'export const App = 2\n')
  result = buildMeta()
  ok('dirty product build records dirty=true', result.status === 0 && meta().dirty === true, `exit=${result.status}`)
  writeFileSync(join(portal, 'src/App.tsx'), 'export const App = 1\n')
  result = pack()
  ok('old dirty metadata rejected after source restore', result.status !== 0 && /未提交|dirty/.test(result.stderr), result.stderr.trim())

  result = buildMeta()
  ok('clean rebuild after restore', result.status === 0 && meta().dirty === false, result.stderr.trim())
  result = pack()
  ok('clean verified build packages', result.status === 0, result.stderr.trim())
  const manifest = JSON.parse(readFileSync(join(tmp, 'target/lab-portal-release/manifest.json'), 'utf8'))
  ok('manifest source_ref equals git HEAD', manifest.source_ref === head, `${manifest.source_ref} vs ${head}`)

  writeFileSync(join(deploy, 'nginx.conf'), 'server { listen 8081; }\n')
  result = buildMeta()
  ok('dirty deploy input records dirty=true', result.status === 0 && meta().dirty === true)
  git(tmp, 'checkout', '--', 'deploy/lab-portal-candidate/nginx.conf')

  result = run(node, [join(portal, 'scripts/write-build-metadata.mjs')], {
    cwd: portal,
    env: {
      ...process.env,
      VITE_PORTAL_ENV: 'production',
      VITE_ALLOW_FIXTURE: 'false',
      VITE_CODER_ACCESS_URL: 'https://coder-candidate.lab.internal',
      VITE_CODER_APP_HOSTNAME: '*.apps.coder-candidate.lab.internal',
      PORTAL_SOURCE_REF: 'deadbeefdeadbeefdeadbeefdeadbeefdeadbeef',
    },
  })
  ok('PORTAL_SOURCE_REF cannot override git HEAD', result.status !== 0 && /不一致/.test(result.stderr), result.stderr.trim())
} finally {
  rmSync(tmp, { recursive: true, force: true })
}

// ---------- 2. validate-candidate 失败关闭 ----------
const validator = join(repo, 'deploy/lab-portal-candidate/scripts/validate-candidate.mjs')
const fakeBin = mkdtempSync(join(tmpdir(), 'lab-portal-fake-kubectl-'))
try {
  // 缺 kubectl：PATH 置空目录。
  const emptyBin = mkdtempSync(join(tmpdir(), 'lab-portal-empty-bin-'))
  let result = run(node, [validator, '--review'], { env: { ...process.env, PATH: emptyBin } })
  ok('missing kubectl fails closed', result.status !== 0, result.stderr.trim().split('\n')[0])
  rmSync(emptyBin, { recursive: true, force: true })

  // fake kubectl：version 成功但 kustomize 失败。
  const failing = join(fakeBin, 'kubectl')
  writeFileSync(failing, '#!/bin/sh\ncase "$1" in version) exit 0;; *) echo "render boom" >&2; exit 9;; esac\n')
  chmodSync(failing, 0o755)
  result = run(node, [validator, '--review'], { env: { ...process.env, PATH: fakeBin } })
  ok('kustomize failure fails closed', result.status !== 0 && /渲染失败/.test(result.stderr), result.stderr.trim().split('\n')[0])

  // fake kubectl：kustomize 成功但输出为空。
  writeFileSync(failing, '#!/bin/sh\ncase "$1" in version) exit 0;; *) exit 0;; esac\n')
  result = run(node, [validator, '--review'], { env: { ...process.env, PATH: fakeBin } })
  ok('empty render fails closed', result.status !== 0 && /输出为空/.test(result.stderr), result.stderr.trim().split('\n')[0])

  // 真实 kubectl/kustomize：review 成功并写出非空清单（占位符仅允许 review）。
  const output = join(fakeBin, 'rendered.yaml')
  result = run(node, [validator, '--review', '--output', output])
  ok('real kustomize review succeeds', result.status === 0, result.stderr.trim())
  const rendered = existsSync(output) ? readFileSync(output, 'utf8') : ''
  ok(
    'rendered output non-empty and has four objects',
    rendered.trim().length > 0 && ['Namespace', 'Deployment', 'Service', 'NetworkPolicy'].every((kind) => rendered.includes(`kind: ${kind}`)),
  )

  // 默认模式：占位符未解析应拒绝，但仍写出非空渲染供排查。
  result = run(node, [validator, '--output', join(fakeBin, 'blocked.yaml')])
  ok('unresolved inputs fail default mode', result.status !== 0, result.stderr.trim().split('\n')[0])
} finally {
  rmSync(fakeBin, { recursive: true, force: true })
}

if (failures > 0) {
  console.error(`regress-release: ${failures} failure(s)`)
  process.exit(1)
}
console.log('regress-release: all provenance/validator regressions passed')
