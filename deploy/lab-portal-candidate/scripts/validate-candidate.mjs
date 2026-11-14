#!/usr/bin/env node
// 离线候选校验：渲染失败/kubectl 缺失/空输出一律失败关闭；--review 只允许
// “部署输入尚未填写”，不允许把语法/渲染错误当成功。
import { spawnSync } from 'node:child_process'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const args = process.argv.slice(2)
const review = args.includes('--review')
const outputArg = args.indexOf('--output')
const output =
  outputArg >= 0 && args[outputArg + 1]
    ? resolve(args[outputArg + 1])
    : resolve(dirname(fileURLToPath(import.meta.url)), '../../../target/lab-portal-candidate' + (review ? '.review' : '') + '.yaml')

const dir = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const deployment = readFileSync(join(dir, 'k8s/deployment.yaml'), 'utf8')
const policy = readFileSync(join(dir, 'k8s/networkpolicy.yaml'), 'utf8')

function fail(message) {
  console.error(`validate-candidate: ${message}`)
  process.exit(1)
}

// 1) 缺工具 = 无法验证 = 失败关闭（review 也不能绕过）。
const probe = spawnSync('kubectl', ['version', '--client'], { encoding: 'utf8' })
if (probe.error || probe.status !== 0) {
  fail('kubectl 不可用，无法离线渲染；拒绝给出可部署/评审通过结论')
}

// 2) 渲染失败或空输出 = 失败关闭，不再 catch 成“工具不可用”。
const render = spawnSync('kubectl', ['kustomize', join(dir, 'k8s')], { encoding: 'utf8' })
if (render.error || render.status !== 0) {
  fail(`kustomize 渲染失败：${(render.stderr || render.error?.message || '').trim()}`)
}
const rendered = render.stdout ?? ''
if (!rendered.trim()) fail('kustomize 输出为空')

// 3) 结构检查：必须是非空文档集，且包含预期四类对象。
const docs = rendered.split(/^---\s*$/m).filter((doc) => doc.trim())
for (const [index, doc] of docs.entries()) {
  if (!/^apiVersion:\s*\S+/m.test(doc) || !/^kind:\s*\S+/m.test(doc) || !/^\s+name:\s*\S+/m.test(doc)) {
    fail(`渲染文档 #${index + 1} 缺少 apiVersion/kind/metadata.name`)
  }
}
const kinds = docs.map((doc) => /^kind:\s*(\S+)/m.exec(doc)?.[1]).filter(Boolean)
for (const expected of ['Namespace', 'Deployment', 'Service', 'NetworkPolicy']) {
  if (!kinds.includes(expected)) fail(`渲染结果缺少 ${expected}`)
}

// 4) 部署输入完整性（review 可只报告未填写项，但仍写出非空渲染结果）。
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

mkdirSync(dirname(output), { recursive: true })
writeFileSync(output, rendered)

if (errors.length > 0) {
  console.error(`validate-candidate: ${review ? 'review-only：部署输入未填写' : '候选不可部署'}`)
  for (const error of errors) console.error(`  - ${error}`)
  console.error(`  渲染结果已写入 ${output}（非空，仅供评审；未 apply）`)
  process.exit(review ? 0 : 1)
}

console.log(
  `validate-candidate: 渲染与输入检查通过（${docs.length} 个对象），输出 ${output}${review ? '（review-only，未部署）' : '（未 apply）'}`,
)
