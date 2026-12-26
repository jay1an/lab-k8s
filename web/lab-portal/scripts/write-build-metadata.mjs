#!/usr/bin/env node
// 将构建时不可变信息写入 dist/build-metadata.json；打包器只信任这份元数据，
// 不用打包时的环境变量给旧 dist 贴新 ref/hostname。
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')

function fail(message) {
  console.error(`write-build-metadata: ${message}`)
  process.exit(1)
}

function sha256File(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex')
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

const environment = process.env.VITE_PORTAL_ENV ?? 'production'
if (!['production', 'review', 'demo'].includes(environment)) fail(`非法 VITE_PORTAL_ENV: ${environment}`)
const fixtureAllowed = process.env.VITE_ALLOW_FIXTURE === 'true'
if (environment === 'production' && fixtureAllowed) fail('正式构建不能开启 fixture')

const accessUrl = process.env.VITE_CODER_ACCESS_URL ?? ''
const appHostname = process.env.VITE_CODER_APP_HOSTNAME ?? ''
if (environment === 'production') {
  if (!accessUrl || !appHostname) fail('正式构建必须提供 VITE_CODER_ACCESS_URL / VITE_CODER_APP_HOSTNAME')
  let parsed
  try {
    parsed = new URL(accessUrl)
  } catch {
    fail('VITE_CODER_ACCESS_URL 不是合法 URL')
  }
  if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.search || parsed.hash) {
    fail('VITE_CODER_ACCESS_URL 必须是 https origin（无凭据/query/fragment）')
  }
  if (parsed.pathname !== '/' && parsed.pathname !== '') fail('VITE_CODER_ACCESS_URL 不能带路径')
  if (!/^\*\.[A-Za-z0-9.-]+$/.test(appHostname)) fail('VITE_CODER_APP_HOSTNAME 必须是 *.hostname（不带 scheme/路径）')
  for (const value of [accessUrl, appHostname]) {
    if (/REPLACE|CHANGEME|example\.com/i.test(value)) fail(`公开配置含占位符：${value}`)
  }
}

let gitRoot = null
try {
  gitRoot = execFileSync('git', ['rev-parse', '--show-toplevel'], { cwd: root, encoding: 'utf8' }).trim()
} catch {
  gitRoot = null
}

let sourceRef = ''
let dirty = null
let sourceVerified = false
if (gitRoot) {
  const head = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: gitRoot, encoding: 'utf8' }).trim()
  const provided = (process.env.PORTAL_SOURCE_REF ?? '').trim()
  if (provided && provided !== head) fail(`PORTAL_SOURCE_REF(${provided.slice(0, 12)}) 与 git HEAD(${head.slice(0, 12)}) 不一致`)
  sourceRef = head
  // 必须从仓库根检查产品与部署输入；之前从 web/lab-portal 查嵌套路径会漏报脏文件。
  dirty =
    execFileSync('git', ['status', '--porcelain', '--', 'web/lab-portal', 'deploy/lab-portal-candidate', 'services/lab-runtime/internal/training/examples'], {
      cwd: gitRoot,
      encoding: 'utf8',
    }).trim() !== ''
  sourceVerified = true
} else {
  sourceRef = (process.env.PORTAL_SOURCE_REF ?? '').trim()
  if (!sourceRef) fail('没有 git 历史时必须提供 PORTAL_SOURCE_REF')
  // 无 Git 时这是构建方自报值，不能当作已验证来源；Docker 构建会记录该边界。
  sourceVerified = false
}

const files = walk(dist)
  .filter((path) => !path.endsWith('build-metadata.json'))
  .map((path) => {
    const body = readFileSync(path)
    return { path: relative(dist, path).split('\\').join('/'), bytes: body.length, sha256: createHash('sha256').update(body).digest('hex') }
  })

// A release can be rebuilt from the original commit after a handover.
// Local builds without a supplied epoch keep their actual wall clock.
const epoch = process.env.SOURCE_DATE_EPOCH
if (epoch !== undefined && !/^\d{1,11}$/.test(epoch)) fail('SOURCE_DATE_EPOCH 必须是 Unix 秒数')
const metadata = {
  schema_version: 1,
  product: 'lab-portal',
  source_ref: sourceRef,
  git_available: Boolean(gitRoot),
  source_verified: sourceVerified,
  dirty,
  built_at: (epoch === undefined ? new Date() : new Date(Number(epoch) * 1000)).toISOString(),
  environment,
  fixture_allowed: fixtureAllowed,
  config: {
    base: '/lab/',
    api_base: '/api/v2/lab/platform',
    coder_access_url: accessUrl || null,
    coder_app_hostname: appHostname || null,
  },
  inputs: {
    lockfile_sha256: sha256File(join(root, 'package-lock.json')),
    vite_config_sha256: sha256File(join(root, 'vite.config.ts')),
    nginx_conf_sha256: existsSync(join(root, '../../deploy/lab-portal-candidate/nginx.conf'))
      ? sha256File(join(root, '../../deploy/lab-portal-candidate/nginx.conf'))
      : null,
    dockerfile_sha256: existsSync(join(root, '../../deploy/lab-portal-candidate/Dockerfile'))
      ? sha256File(join(root, '../../deploy/lab-portal-candidate/Dockerfile'))
      : null,
  },
  files,
}

writeFileSync(join(dist, 'build-metadata.json'), JSON.stringify(metadata, null, 2) + '\n')
console.log(
  `write-build-metadata: ${files.length} files, env=${environment}, fixture=${fixtureAllowed}, ref=${sourceRef.slice(0, 12)}, verified=${sourceVerified}, dirty=${dirty === null ? 'unknown(no-git)' : dirty}`,
)
