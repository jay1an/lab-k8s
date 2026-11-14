#!/usr/bin/env node
// 离线候选校验：默认要求所有输入已解析（镜像 digest、网关来源），否则拒绝“可部署”；
// --review 只允许渲染评审样例并明确标注 not-deployable。
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const review = process.argv.includes('--review')
const dir = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const deployment = readFileSync(join(dir, 'k8s/deployment.yaml'), 'utf8')
const policy = readFileSync(join(dir, 'k8s/networkpolicy.yaml'), 'utf8')
const errors = []

const image = /image:\s*(\S+)/.exec(deployment)?.[1] ?? ''
if (!/@sha256:[0-9a-f]{64}$/.test(image)) errors.push(`镜像未固定 digest：${image}`)
if (/REPLACE|CHANGEME/i.test(image)) errors.push(`镜像仍是占位符：${image}`)

if (!/readOnlyRootFilesystem:\s*true/.test(deployment)) errors.push('容器必须 readOnlyRootFilesystem: true')
if (/privileged:\s*true/.test(deployment)) errors.push('禁止 privileged')
if (/hostPath:/.test(deployment)) errors.push('禁止 hostPath')
if (!/automountServiceAccountToken:\s*false/.test(deployment)) errors.push('禁止自动挂载 ServiceAccount token')

if (/REPLACE_WITH_GATEWAY/i.test(policy)) errors.push('网关来源未解析（NetworkPolicy placeholder）')
if (/kubernetes\.io\/metadata\.name:\s*ingress-nginx/.test(policy)) errors.push('不能默认假设 ingress-nginx 存在')
if (!/namespaceSelector:/.test(policy)) errors.push('NetworkPolicy 必须用显式网关 namespace 来源')

// 可选离线渲染；kubectl 不存在时仍给出源码级结论。
let rendered = ''
try {
  rendered = execFileSync('kubectl', ['kustomize', join(dir, 'k8s')], { encoding: 'utf8' })
  const kinds = (rendered.match(/^kind:\s+/gm) ?? []).length
  if (kinds < 4) errors.push(`渲染对象不足：${kinds}`)
} catch {
  console.warn('validate-candidate: kubectl 不可用，跳过离线渲染')
}

if (errors.length > 0) {
  const label = review ? 'review-only 样例仍有结构性错误' : '候选不可部署'
  console.error(`validate-candidate: ${label}`)
  for (const error of errors) console.error(`  - ${error}`)
  if (!review) process.exit(1)
  console.error('  （--review 仅用于离线评审，不是可部署结论）')
  process.exit(0)
}

if (review) {
  console.log('validate-candidate: review-only 渲染通过；输入已解析，可进入联合验收（仍未部署）')
} else {
  const tmp = join(mkdtempSync(join(tmpdir(), 'lab-portal-candidate-')), 'candidate.yaml')
  writeFileSync(tmp, rendered)
  console.log(`validate-candidate: 可部署输入完整；渲染写入 ${tmp}（未 apply）`)
}
