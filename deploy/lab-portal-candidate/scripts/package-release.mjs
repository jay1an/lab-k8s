#!/usr/bin/env node
// 生成可重建静态发布包与 manifest；构建产物写入忽略的 target/，不进 Git。
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const repo = resolve(here, '../../..')
const portal = join(repo, 'web/lab-portal')
const dist = join(portal, 'dist')
const outRoot = join(repo, 'target/lab-portal-release')
const out = join(outRoot, 'portal')

function fail(message) {
  console.error(`package-release: ${message}`)
  process.exit(1)
}

if (!existsSync(join(dist, 'index.html'))) fail('dist 不存在，请先运行 npm run build')
if (!process.env.VITE_CODER_ACCESS_URL || !process.env.VITE_CODER_APP_HOSTNAME) {
  fail('缺少 VITE_CODER_ACCESS_URL / VITE_CODER_APP_HOSTNAME：候选公开配置未确定时拒绝生成发布包')
}

const dirty = execFileSync('git', ['status', '--porcelain', '--', 'web/lab-portal'], { cwd: repo, encoding: 'utf8' }).trim()
if (dirty) fail('web/lab-portal 有未提交改动，无法生成可追溯发布包')

// 正式包必须通过“无演示数据/无开发 token”检查。
execFileSync(process.execPath, [join(portal, 'scripts/check-production-bundle.mjs')], { cwd: portal, stdio: 'inherit' })

rmSync(outRoot, { recursive: true, force: true })
mkdirSync(out, { recursive: true })
cpSync(dist, out, { recursive: true })

function walk(dir) {
  const files = []
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) files.push(...walk(path))
    else files.push(path)
  }
  return files.sort()
}

const files = walk(out).map((path) => {
  const body = readFileSync(path)
  return {
    path: relative(out, path).split('\\').join('/'),
    bytes: body.length,
    sha256: createHash('sha256').update(body).digest('hex'),
  }
})

const sourceRef = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).trim()
const pkg = JSON.parse(readFileSync(join(portal, 'package.json'), 'utf8'))
const manifest = {
  name: 'lab-portal-candidate',
  version: pkg.version,
  source_ref: sourceRef,
  built_at: new Date().toISOString(),
  build: {
    command: 'npm run build',
    base: '/lab/',
    api_base: '/api/v2/lab/platform',
    environment: process.env.VITE_PORTAL_ENV ?? 'production',
    fixture_allowed: false,
    coder_access_url: process.env.VITE_CODER_ACCESS_URL ?? null,
    coder_app_hostname: process.env.VITE_CODER_APP_HOSTNAME ?? null,
  },
  files,
}

writeFileSync(join(outRoot, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n')
writeFileSync(
  join(outRoot, 'hashes.txt'),
  files.map((file) => `${file.sha256}  ${file.path}`).join('\n') + '\n',
)

console.log(`package-release: ${out}`)
console.log(`package-release: ${join(outRoot, 'manifest.json')} (source ${sourceRef.slice(0, 12)}, ${files.length} files)`)
for (const file of files) console.log(`  ${file.sha256}  ${file.path}`)
