#!/usr/bin/env node
// 正式候选构建检查：演示数据、开发会话 token 与 fixture 入口不得进入 dist。
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const dist = join(root, 'dist')

function fail(message) {
  console.error(`check-production-bundle: ${message}`)
  process.exit(1)
}

function walk(dir) {
  const files = []
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) files.push(...walk(path))
    else files.push(path)
  }
  return files
}

const html = readFileSync(join(dist, 'index.html'), 'utf8')
if (!/<html[^>]+lang="zh-CN"/i.test(html)) fail('index.html 的 lang 必须是 zh-CN')
if (!/<title>实验室门户<\/title>/.test(html)) fail('index.html 标题必须为“实验室门户”')

const markers = [
  'Demo basic',
  'demo-basic',
  'demo-onboarding',
  'compute-demo-01',
  'demo-training',
  'fixture-only-csrf',
  'member-session-token',
  'admin-session-token',
  'advanced-session-token',
  'token=member',
  'VITE_ALLOW_FIXTURE',
]

const files = walk(dist).filter((path) => /\.(js|css|html)$/.test(path))
for (const path of files) {
  const name = path.slice(dist.length + 1)
  if (/fixtures?[-.]/i.test(name)) fail(`发现疑似演示数据 chunk：${name}`)
  const body = readFileSync(path, 'utf8')
  for (const marker of markers) {
    if (body.includes(marker)) fail(`${name} 含演示/开发标记：${marker}`)
  }
}

console.log(`check-production-bundle: OK（${files.length} 个文件，无演示数据/开发 token/fixture 入口）`)
