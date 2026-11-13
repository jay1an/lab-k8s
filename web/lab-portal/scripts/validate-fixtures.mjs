#!/usr/bin/env node
// Structural check of the coordinator fixtures against the frozen public DTOs.
// This is intentionally a small, dependency-free validator for the fields the
// portal actually renders. It is not a general JSON Schema implementation.
import { readFileSync, readdirSync } from 'node:fs'
import { join, dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const fixtureDir = resolve(root, 'src/fixtures/me')

const TIERS = new Set(['basic', 'gpu', 'advanced'])
const ACCOUNT_STATUS = new Set(['active', 'suspended'])
const HOME_STATUS = new Set(['NOT_CONFIGURED', 'PROVISIONING', 'READY', 'FAILED', 'SUSPENDED'])
const POOLS = new Set(['cpu', 'gpu-standard', 'gpu-premium', 'system'])
const USAGE_SOURCES = new Set(['ledger', 'mixed', 'unknown'])
const GRANT_STATES = new Set(['SCHEDULED', 'ACTIVE', 'EXPIRED', 'REVOKED', 'EXHAUSTED'])
const ENFORCE = new Set(['project_quota', 'filesystem_quota', 'unknown'])

const errors = []
let checked = 0

function isObject(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}
function isInt(value) {
  return Number.isInteger(value)
}
function nullable(value, check, label) {
  if (value === null) return
  if (!check(value)) errors.push(`${label} must be null or the expected type`)
}
function requireKey(obj, key, label) {
  if (!(key in obj)) errors.push(`${label}.${key} is required`)
}

const usageFields = [
  'cpu_millicores',
  'memory_bytes',
  'gpu_standard',
  'gpu_premium',
  'workspaces',
  'scratch_bytes',
  'home_bytes',
]

// Budget uses `max_workspaces`; usage and effective use `workspaces`.
const budgetFields = usageFields.map((field) => (field === 'workspaces' ? 'max_workspaces' : field))

function checkUsage(obj, label, fields = usageFields) {
  if (!isObject(obj)) return errors.push(`${label} must be an object`)
  for (const field of fields) {
    if (!(field in obj)) errors.push(`${label}.${field} is required (null is allowed)`)
    const value = obj[field]
    if (value !== null && value !== undefined && !isInt(value)) {
      errors.push(`${label}.${field} must be an integer or null`)
    }
    if (typeof value === 'number' && value < 0) errors.push(`${label}.${field} must be >= 0`)
  }
}

function checkMe(me, file) {
  for (const key of ['subject', 'usage', 'grants', 'home', 'pools', 'csrf_token']) requireKey(me, key, file)
  const subject = me.subject
  if (!isObject(subject)) errors.push(`${file}.subject must be an object`)
  else {
    for (const key of ['coder_user_id', 'username', 'tier', 'is_admin', 'status']) {
      requireKey(subject, key, `${file}.subject`)
    }
    if (!TIERS.has(subject.tier)) errors.push(`${file}.subject.tier has invalid enum ${subject.tier}`)
    if (!ACCOUNT_STATUS.has(subject.status)) errors.push(`${file}.subject.status has invalid enum ${subject.status}`)
    if (typeof subject.is_admin !== 'boolean') errors.push(`${file}.subject.is_admin must be a boolean`)
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(subject.coder_user_id)) {
      errors.push(`${file}.subject.coder_user_id must be a canonical UUID`)
    }
  }

  const usage = me.usage
  if (!isObject(usage)) errors.push(`${file}.usage must be an object`)
  else {
    for (const key of ['limits', 'usage', 'reserved', 'effective']) {
      requireKey(usage, key, `${file}.usage`)
      checkUsage(usage[key], `${file}.usage.${key}`, key === 'limits' ? budgetFields : usageFields)
    }
    if (!USAGE_SOURCES.has(usage.usage_source)) {
      errors.push(`${file}.usage.usage_source has invalid enum ${usage.usage_source}`)
    }
    if (usage.usage_source === 'unknown') {
      const unknownEverywhere = usageFields.every((field) => usage.usage?.[field] === null)
      if (!unknownEverywhere) errors.push(`${file}.usage.usage_source=unknown requires null real usage values`)
    }
    // Unknown values must stay null rather than being flattened to zero.
    if (usage.usage?.home_bytes !== null && usage.usage?.home_bytes !== undefined) {
      errors.push(`${file}.usage.usage.home_bytes: fixtures do not provide a real Home usage; keep it null`)
    }
  }

  const home = me.home
  if (!isObject(home)) errors.push(`${file}.home must be an object`)
  else {
    if (!HOME_STATUS.has(home.status)) errors.push(`${file}.home.status has invalid enum ${home.status}`)
    if (!isObject(home.quota)) errors.push(`${file}.home.quota must be an object`)
    else {
      if (typeof home.quota.configured !== 'boolean') errors.push(`${file}.home.quota.configured must be a boolean`)
      if (home.quota.configured === false) {
        if (home.quota.hard_limit_bytes !== null) {
          errors.push(`${file}.home.quota.hard_limit_bytes must be null when configured=false`)
        }
        if (home.status === 'READY') {
          errors.push(`${file}.home.status must not be READY when quota.configured=false`)
        }
      }
      nullable(home.quota.used_bytes, isInt, `${file}.home.quota.used_bytes`)
      if (home.quota.enforce !== undefined && !ENFORCE.has(home.quota.enforce)) {
        errors.push(`${file}.home.quota.enforce has invalid enum ${home.quota.enforce}`)
      }
    }
    if (home.status !== 'READY' && home.quota?.configured === true && home.status === 'NOT_CONFIGURED') {
      errors.push(`${file}.home.status NOT_CONFIGURED conflicts with quota.configured=true`)
    }
  }

  if (!Array.isArray(me.pools)) errors.push(`${file}.pools must be an array`)
  else {
    for (const [index, pool] of me.pools.entries()) {
      const label = `${file}.pools[${index}]`
      if (!POOLS.has(pool.id)) errors.push(`${label}.id has invalid enum ${pool.id}`)
      if (typeof pool.open !== 'boolean') errors.push(`${label}.open must be a boolean`)
      if (!Array.isArray(pool.requires_approval_for)) errors.push(`${label}.requires_approval_for must be an array`)
      if (pool.open === false && !pool.closed_reason) errors.push(`${label} closed pool must carry a closed_reason`)
      if (pool.gpu_count_total !== null && !isInt(pool.gpu_count_total)) {
        errors.push(`${label}.gpu_count_total must be an integer or null`)
      }
    }
    if (me.pools.find((pool) => pool.id === 'gpu-premium')?.open !== false) {
      errors.push(`${file}: the premium pool must be closed in this pilot`)
    }
  }

  if (!Array.isArray(me.grants)) errors.push(`${file}.grants must be an array`)
  else {
    for (const [index, grant] of me.grants.entries()) {
      const label = `${file}.grants[${index}]`
      if (!GRANT_STATES.has(grant.state)) errors.push(`${label}.state has invalid enum ${grant.state}`)
      if (grant.spec?.pool !== undefined && !POOLS.has(grant.spec.pool)) {
        errors.push(`${label}.spec.pool has invalid enum ${grant.spec.pool}`)
      }
    }
  }

  if (typeof me.csrf_token !== 'string' || me.csrf_token.length === 0) {
    errors.push(`${file}.csrf_token must be a non-empty string (fixture placeholder is fine)`)
  }
}

let files = []
try {
  files = readdirSync(fixtureDir).filter((name) => name.endsWith('.json')).sort()
} catch {
  errors.push(`fixture directory not found: ${fixtureDir}`)
}
if (files.length === 0) errors.push('no fixtures found')

for (const file of files) {
  const path = join(fixtureDir, file)
  let me
  try {
    me = JSON.parse(readFileSync(path, 'utf8'))
  } catch (error) {
    errors.push(`${file}: invalid JSON (${error.message})`)
    continue
  }
  checked += 1
  checkMe(me, file)
}

if (errors.length > 0) {
  console.error(`validate-fixtures: ${errors.length} problem(s) in ${checked} fixture(s)`)
  for (const error of errors) console.error(`  - ${error}`)
  process.exit(1)
}

console.log(`validate-fixtures: OK (${checked} fixtures, required fields, enums and null semantics)`)
