#!/usr/bin/env node
// Verifies that the committed TypeScript schema was generated from exactly the
// frozen public contract. Fails loudly if the contract hash changed without a
// regeneration, or if openapi-typescript is unavailable.
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { readFileSync, existsSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const contractPath = resolve(root, '../../contracts/portal-public.v1.1.openapi.yaml')
const schemaPath = resolve(root, 'src/api/schema.d.ts')
const hashPath = resolve(root, 'src/api/contract.sha256')

function fail(message) {
  console.error(`check-contract: ${message}`)
  process.exit(1)
}

if (!existsSync(contractPath)) fail(`contract not found at ${contractPath}`)
if (!existsSync(schemaPath)) fail(`generated schema not found at ${schemaPath}; run npm run codegen`)
if (!existsSync(hashPath)) fail(`expected hash file at ${hashPath}`)

const contract = readFileSync(contractPath)
const actual = createHash('sha256').update(contract).digest('hex')
const expected = readFileSync(hashPath, 'utf8').split(/\s+/)[0]
if (actual !== expected) {
  fail(
    `frozen contract hash mismatch\n  expected ${expected}\n  actual   ${actual}\n` +
      'The contract is frozen: do not edit it in this worktree. If the coordinator publishes a new ' +
      'contract, update src/api/contract.sha256, run npm run codegen and re-review the DTO usage.',
  )
}

const binary = resolve(root, 'node_modules/.bin/openapi-typescript')
if (!existsSync(binary)) fail('openapi-typescript is not installed; run npm install')

const tmp = mkdtempSync(join(tmpdir(), 'lab-portal-codegen-'))
const regenerated = join(tmp, 'schema.d.ts')
execFileSync(binary, [contractPath, '-o', regenerated], { stdio: 'pipe' })
const committed = readFileSync(schemaPath, 'utf8')
const fresh = readFileSync(regenerated, 'utf8')
if (committed !== fresh) {
  fail('src/api/schema.d.ts does not match the frozen contract; run npm run codegen and commit the result')
}

console.log(`check-contract: OK (sha256 ${actual.slice(0, 16)}…, generated schema matches contract)`)
