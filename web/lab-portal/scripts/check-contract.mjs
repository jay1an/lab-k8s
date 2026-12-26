#!/usr/bin/env node
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import openapiTS, { COMMENT_HEADER, astToString } from 'openapi-typescript'

const contracts = new URL('../../../contracts/', import.meta.url)
const api = new URL('../src/api/', import.meta.url)
const index = JSON.parse(readFileSync(new URL('portal-apis.json', contracts), 'utf8'))
const args = process.argv.slice(2)
const write = args[0] === '--write'
if (write) args.shift()
const keys = args.length ? args : Object.keys(index)

const outputs = new Map()
for (const key of keys) {
  if (!Object.hasOwn(index, key)) throw new Error('Unknown contract ' + key)
  const { document, pin, types } = index[key]
  const input = new URL(document, contracts)
  const digest = createHash('sha256').update(readFileSync(input)).digest('hex')
  if (pin && digest !== readFileSync(new URL(pin, api), 'utf8').trim().split(/\s+/)[0]) {
    throw new Error(document + ' differs from ' + pin + '. Review the version change and DTOs first.')
  }
  if (outputs.has(types)) throw new Error('Duplicate type output ' + types)
  const fresh = COMMENT_HEADER + astToString(await openapiTS(input))
  if (!write && fresh !== readFileSync(new URL(types, api), 'utf8')) {
    throw new Error(types + ' differs from ' + document + '. Run npm run codegen -- ' + key)
  }
  outputs.set(types, fresh)
  console.log(key, digest.slice(0, 16), types)
}
// Validate every input before replacing any generated file. Pins require explicit review.
if (write) {
  for (const [name, text] of outputs) writeFileSync(new URL(name, api), text)
}
