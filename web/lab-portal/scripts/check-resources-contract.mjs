#!/usr/bin/env node
// 校验 v1.2 资源扩展的生成类型与冻结契约一致（与 v1.1 的检查彼此独立）。
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const contractPath = resolve(root, '../../contracts/portal-resources-access.v1.2.openapi.json')
const schemaPath = resolve(root, 'src/api/resources-schema.d.ts')
const hashPath = resolve(root, 'src/api/resources-contract.sha256')

function fail(message) {
  console.error(`check-resources-contract: ${message}`)
  process.exit(1)
}

if (!existsSync(contractPath)) fail(`契约不存在：${contractPath}`)
if (!existsSync(schemaPath)) fail(`生成的类型不存在：${schemaPath}，请运行 npm run codegen:resources`)
if (!existsSync(hashPath)) fail(`哈希文件不存在：${hashPath}`)

const contract = readFileSync(contractPath)
const actual = createHash('sha256').update(contract).digest('hex')
const expected = readFileSync(hashPath, 'utf8').split(/\s+/)[0]
if (actual !== expected) {
  fail(
    `冻结契约哈希不一致\n  expected ${expected}\n  actual   ${actual}\n` +
      '契约由统筹冻结；如需更新，应由统筹发布新版本，再更新哈希并重新生成类型。',
  )
}

const binary = resolve(root, 'node_modules/.bin/openapi-typescript')
if (!existsSync(binary)) fail('未安装 openapi-typescript，请先 npm install')

const tmp = mkdtempSync(join(tmpdir(), 'lab-portal-resources-codegen-'))
const regenerated = join(tmp, 'resources-schema.d.ts')
execFileSync(binary, [contractPath, '-o', regenerated], { stdio: 'pipe' })
if (readFileSync(schemaPath, 'utf8') !== readFileSync(regenerated, 'utf8')) {
  fail('src/api/resources-schema.d.ts 与冻结契约不一致，请运行 npm run codegen:resources 并提交结果')
}

console.log(`check-resources-contract: OK (sha256 ${actual.slice(0, 16)}…, 生成类型与契约一致)`)
