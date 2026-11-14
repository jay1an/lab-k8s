#!/usr/bin/env node
// 结构校验 R5 合成样例：必填字段、枚举、数量边界和安全 URL 规则。
// 这不是通用 JSON Schema 实现，但覆盖页面实际消费的字段与冻结约束。
import { readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const dir = resolve(root, 'src/fixtures/resources')
const errors = []

const read = (name) => JSON.parse(readFileSync(join(dir, name), 'utf8'))
const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value)
const isInt = (value) => Number.isInteger(value) && value >= 0

function requireFields(object, fields, label) {
  for (const field of fields) {
    if (!(field in object)) errors.push(`${label}.${field} 缺失`)
  }
}

function checkSources(sources, label) {
  requireFields(sources, ['inventory', 'allocations', 'metrics', 'gpu_telemetry'], label)
  for (const [key, source] of Object.entries(sources)) {
    if (!isObject(source)) {
      errors.push(`${label}.${key} 必须是对象`)
      continue
    }
    requireFields(source, ['status', 'observed_at', 'fresh_until', 'reason_code'], `${label}.${key}`)
    if (!['fresh', 'stale', 'unavailable', 'unknown'].includes(source.status)) {
      errors.push(`${label}.${key}.status 枚举非法：${source.status}`)
    }
  }
}

const snapshot = read('resources-mixed-synthetic.json')
requireFields(snapshot, ['generated_at', 'sources', 'summary', 'nodes'], 'snapshot')
checkSources(snapshot.sources, 'snapshot.sources')
if (snapshot.summary.scope !== 'compute') errors.push('summary.scope 必须是 compute')
if (!Number.isInteger(snapshot.summary.node_count)) errors.push('summary.node_count 必须是整数')
for (const key of ['capacity', 'allocatable']) {
  const vector = snapshot.summary[key]
  for (const field of ['cpu_millis', 'memory_bytes', 'gpu_cards']) {
    if (!isInt(vector?.[field])) errors.push(`summary.${key}.${field} 必须是非负整数`)
  }
}
for (const [index, node] of snapshot.nodes.entries()) {
  const label = `nodes[${index}]`
  requireFields(
    node,
    ['name', 'role', 'role_note', 'ready', 'cordoned', 'workspace_eligible', 'capacity', 'allocatable', 'allocated', 'remaining', 'usage', 'physical_gpu_count', 'gpu_devices_complete', 'gpu_devices', 'sources'],
    label,
  )
  if (!['compute', 'control', 'storage', 'other'].includes(node.role)) errors.push(`${label}.role 非法`)
  checkSources(node.sources, `${label}.sources`)
  if (node.gpu_devices.length > 64) errors.push(`${label}.gpu_devices 超过 64 张`)
  for (const [deviceIndex, device] of node.gpu_devices.entries()) {
    const dl = `${label}.gpu_devices[${deviceIndex}]`
    requireFields(device, ['index', 'model', 'memory_total_bytes', 'memory_used_bytes', 'utilization_percent', 'allocation', 'pool_id', 'permission_label'], dl)
    if (!['allocated', 'unallocated', 'unknown'].includes(device.allocation)) errors.push(`${dl}.allocation 非法`)
    if (device.pool_id !== null && !['gpu-standard', 'gpu-premium'].includes(device.pool_id)) {
      errors.push(`${dl}.pool_id 非法`)
    }
    if (device.utilization_percent !== null && (device.utilization_percent < 0 || device.utilization_percent > 100)) {
      errors.push(`${dl}.utilization_percent 越界`)
    }
    if (device.memory_total_bytes !== null && device.memory_used_bytes !== null && device.memory_used_bytes > device.memory_total_bytes) {
      errors.push(`${dl} 显存占用大于单卡总量`)
    }
  }
}

const workspaces = read('workspaces-own-synthetic.json')
if (!Array.isArray(workspaces.items)) errors.push('workspaces.items 必须是数组')
for (const [index, workspace] of (workspaces.items ?? []).entries()) {
  const label = `workspaces.items[${index}]`
  requireFields(workspace, ['id', 'owner_id', 'owner_name', 'name', 'status', 'agent_status', 'coder_url', 'observed_at'], label)
  if (!/^https:\/\//.test(workspace.coder_url)) errors.push(`${label}.coder_url 必须是 https`)
  if (!['running', 'starting', 'stopping', 'stopped', 'failed', 'deleting', 'deleted', 'unknown'].includes(workspace.status)) {
    errors.push(`${label}.status 非法`)
  }
}

const connections = read('connections-synthetic.json')
requireFields(connections, ['workspace_id', 'workspace_status', 'coder_url', 'observed_at', 'items'], 'connections')
const kinds = new Set()
for (const [index, item] of (connections.items ?? []).entries()) {
  const label = `connections.items[${index}]`
  requireFields(item, ['kind', 'status', 'access_mode', 'href', 'command', 'reason_code'], label)
  kinds.add(item.kind)
  if (item.href !== null && !/^https:\/\//.test(item.href)) errors.push(`${label}.href 必须是 https 或 null`)
  if (item.kind === 'ssh' && item.command !== null && /(token|cookie|secret|password)=/i.test(item.command)) {
    errors.push(`${label}.command 疑似包含凭据`)
  }
}
const requiredKinds = ['terminal', 'jupyterlab', 'vscode_web', 'vscode_desktop', 'ssh', 'ports']
if (connections.items.length !== 6 || requiredKinds.some((kind) => !kinds.has(kind))) {
  errors.push('connections 必须包含六种唯一 kind')
}

if (errors.length > 0) {
  console.error(`validate-resources-fixtures: ${errors.length} 个问题`)
  for (const error of errors) console.error(`  - ${error}`)
  process.exit(1)
}
console.log('validate-resources-fixtures: OK（3 份合成样例：字段、枚举、数量与 URL 规则）')
