#!/usr/bin/env node
// 只打包与 dist/build-metadata.json 完全一致的构建；不根据打包时环境给旧 dist
// 贴上新的 source_ref/hostname。构建产物写入忽略的 target/。
import { portalIsDirty } from '../../../web/lab-portal/scripts/build-inputs.mjs'
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const repo = resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
const dist = join(repo, 'web/lab-portal/dist')
const metaPath = join(dist, 'build-metadata.json')
const outRoot = join(repo, 'target/lab-portal-release')
const out = join(outRoot, 'html')

function fail(message) {
  console.error(`package-release: ${message}`)
  process.exit(1)
}

if (!existsSync(metaPath)) fail('缺少 dist/build-metadata.json：请用当前源码重新运行 npm run build')
const metadata = JSON.parse(readFileSync(metaPath, 'utf8'))

if (!metadata.source_verified) fail('构建来源未经 git 验证（自报 ref 不能作为发布依据）')
if (metadata.dirty !== false) fail('构建时工作树有未提交改动，不能生成可追溯发布包')
if (metadata.environment !== 'production') fail(`环境必须是 production，实际 ${metadata.environment}`)
if (metadata.fixture_allowed) fail('正式发布包不能允许 fixture')
if (!metadata.config?.coder_access_url || !metadata.config?.coder_app_hostname) fail('构建元数据缺少公开 origin/wildcard')

let access
try {
  access = new URL(metadata.config.coder_access_url)
} catch {
  fail('构建元数据中的公开 origin 非法')
}
if (access.protocol !== 'https:' || access.username || access.password || access.search || access.hash) {
  fail('公开 origin 必须是 https origin')
}
if (!/^\*\.[A-Za-z0-9.-]+$/.test(metadata.config.coder_app_hostname)) fail('app hostname 必须是 *.hostname')
for (const value of [metadata.config.coder_access_url, metadata.config.coder_app_hostname]) {
  if (/REPLACE|CHANGEME|example\.com/i.test(value)) fail(`公开配置含占位符：${value}`)
}

const head = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).trim()
if (metadata.source_ref !== head) fail(`dist 来自 ${metadata.source_ref.slice(0, 12)}，当前 HEAD 是 ${head.slice(0, 12)}`)
if (portalIsDirty(repo)) fail('产品/部署文件有未提交改动，不能生成发布包')

function sha256File(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex')
}

const inputs = {
  vite_config_sha256: sha256File(join(repo, 'web/lab-portal/vite.config.ts')),
  lockfile_sha256: sha256File(join(repo, 'web/lab-portal/package-lock.json')),
  nginx_conf_sha256: sha256File(join(repo, 'deploy/lab-portal-candidate/nginx.conf')),
  dockerfile_sha256: sha256File(join(repo, 'deploy/lab-portal-candidate/Dockerfile')),
}
for (const [key, actual] of Object.entries(inputs)) {
  if (metadata.inputs?.[key] !== actual) fail(`${key} 已变化：构建时 ${metadata.inputs?.[key] ?? '缺失'}，当前 ${actual}`)
}

// 打包时若显式给出 env，必须与编译时一致；绝不用它覆盖 metadata。
if (process.env.VITE_CODER_ACCESS_URL && process.env.VITE_CODER_ACCESS_URL !== metadata.config.coder_access_url) {
  fail('VITE_CODER_ACCESS_URL 与构建元数据不一致')
}
if (process.env.VITE_CODER_APP_HOSTNAME && process.env.VITE_CODER_APP_HOSTNAME !== metadata.config.coder_app_hostname) {
  fail('VITE_CODER_APP_HOSTNAME 与构建元数据不一致')
}

function walk(dir) {
  const files = []
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) files.push(...walk(path))
    else files.push(path)
  }
  return files.sort()
}

const actualFiles = walk(dist)
  .filter((path) => path !== metaPath)
  .map((path) => ({ path: relative(dist, path).split('\\').join('/'), sha256: sha256File(path) }))
const expected = new Map(metadata.files.map((file) => [file.path, file.sha256]))
for (const file of actualFiles) {
  if (expected.get(file.path) !== file.sha256) fail(`dist 文件与构建元数据不一致：${file.path}`)
}
if (expected.size !== actualFiles.length) fail('dist 文件数量与构建元数据不一致（可能混入旧产物）')

// 正式包必须通过演示数据/开发 token 检查。
execFileSync(process.execPath, [join(repo, 'web/lab-portal/scripts/check-production-bundle.mjs')], {
  cwd: join(repo, 'web/lab-portal'),
  stdio: 'inherit',
})

rmSync(outRoot, { recursive: true, force: true })
mkdirSync(out, { recursive: true })
cpSync(dist, out, { recursive: true })

const files = walk(out).map((path) => {
  const body = readFileSync(path)
  return { path: relative(out, path).split('\\').join('/'), bytes: body.length, sha256: createHash('sha256').update(body).digest('hex') }
})

const manifest = {
  name: 'lab-portal-candidate',
  version: JSON.parse(readFileSync(join(repo, 'web/lab-portal/package.json'), 'utf8')).version,
  source_ref: metadata.source_ref,
  built_at: metadata.built_at,
  packaged_at: new Date().toISOString(),
  environment: metadata.environment,
  fixture_allowed: metadata.fixture_allowed,
  config: metadata.config,
  inputs: metadata.inputs,
  files,
}

writeFileSync(join(outRoot, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n')
writeFileSync(join(outRoot, 'hashes.txt'), files.map((file) => `${file.sha256}  ${file.path}`).join('\n') + '\n')

console.log(`package-release: ${out}`)
console.log(`package-release: ${join(outRoot, 'manifest.json')} (source ${metadata.source_ref.slice(0, 12)}, ${files.length} files)`)
for (const file of files) console.log(`  ${file.sha256}  ${file.path}`)
