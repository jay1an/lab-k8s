import { GiB, validSize, workspaceUnits } from '../lib/resourceUnits'
import { hasReadyHome } from '../lib/homeDisk'
import { changed, check, request, sameSiteCoder, uncertain } from './coderSession'
import { uuid } from './uuid'
import { coderCsrfToken } from '../lib/session'
import { gpuAllowance, singleNodeCards } from '../lib/workspace_capacity'
import {
  isCpuTemplate, isGpuTemplate, matchesWorkspaceHardware, supportsPortalHardware, workspaceTemplate,
} from '../lib/workspaceHardware'
import type { PortalApi } from './client'
import type { Me } from './types'
import type { WorkspaceSummary } from './resources-types'
import type { WorkspaceImage } from './environments'

type UserApi = Pick<PortalApi, 'mode' | 'getMe' | 'listWorkspaceImages' | 'getGpuAuthorizations' | 'listGPUTypes'>
type Intent = 'start' | 'stop' | 'update'
type Build = {
  deadline?: string | null
  max_deadline?: string | null
  id: string
  workspace_id: string
  workspace_owner_id: string
  workspace_name: string
  transition: string
  status: string
  template_version_id: string
  job: { status: string }
}
type Official = {
  ttl_ms?: number | null
  id: string
  name: string
  owner_id: string
  latest_build: Build
  template_id: string
  template_name: string
  template_active_version_id: string
  template_require_active_version: boolean
  outdated: boolean
  automatic_updates: string
  dormant_at: string | null
  last_used_at: string
}
export type Snapshot = {
  autoStopAt?: string
  maxStopAt?: string
  ttlMs?: number
  id: string
  name: string
  owner: string
  template: string
  slug: string
  status: string
  build: string
  version: string
  activeVersion: string
  outdated: boolean
  needsUpdate: boolean
  personal?: boolean
  environmentLabels?: ReadonlyMap<string, string>
  lastUsed: number
  canChange: boolean
}
export type StartPlan = {
  cpu: string
  memory: string
  count: number
  typeId: string
  host: string
  environment: string
  personalId: string
}
export interface NewWorkspace {
  autoStopHours?: number
  name: string
  image: WorkspaceImage
  cpu: string
  memory: string
  count: number
  typeId: string
}
export type Move = { id: string; build: string; version: string; transition: 'start' | 'stop'; owner: string; name: string; scheduleUnconfirmed?: boolean }
export const autoStopOptions = [1, 2, 4, 8] as const

export { actionError, sameSiteCoder, watchWorkspaceChange, WorkspaceProblem } from './coderSession'

const stale = '基础环境有更新，请刷新后重新选择。'
const unsupported = '此工作区需要在 Coder 中检查配置。'
const session = '登录账号已变化，请刷新页面。'

function snapshot(item: Official, owner: string): Snapshot {
  const b = item.latest_build
  check(uuid(item.id) && uuid(b.id) && uuid(b.template_version_id) && uuid(item.template_id))
  check(item.owner_id === owner && b.workspace_owner_id === owner && b.workspace_id === item.id && item.name === b.workspace_name)
  return {
    id: item.id, name: item.name, owner, template: item.template_id, slug: item.template_name,
    status: b.status, build: b.id, version: b.template_version_id, activeVersion: item.template_active_version_id,
    outdated: item.outdated,
    needsUpdate: item.outdated && (item.automatic_updates === 'always' || item.template_require_active_version),
    lastUsed: Date.parse(item.last_used_at) || 0,
    ttlMs: item.ttl_ms == null ? 0 : Number.isSafeInteger(item.ttl_ms) && item.ttl_ms >= 0 ? item.ttl_ms : undefined,
    maxStopAt: b.max_deadline && Date.parse(b.max_deadline) > 0 ? b.max_deadline : undefined,
    autoStopAt: b.status === 'running' && b.deadline && Date.parse(b.deadline) > 0 ? b.deadline : undefined,
    canChange: !item.dormant_at && b.job?.status === 'succeeded' && !!workspaceTemplate(item.template_name)
      && ['never', 'always'].includes(item.automatic_updates) && uuid(item.template_active_version_id),
  }
}

// Optional enrichment only. The Policy list always controls visibility of each row.
export async function listSnapshots(api: UserApi, owner: string) {
  const entries = new Map<string, Snapshot>()
  if (!sameSiteCoder(api, owner)) return entries
  const [data, catalog] = await Promise.all([
    request<{ workspaces: Official[] }>('workspaces?q=owner:me&limit=100'),
    api.listWorkspaceImages?.().catch(() => null),
  ])
  const labels = new Map<string, Map<string, string>>()
  for (const image of catalog?.items ?? []) {
    if (image.kind === 'personal') continue
    const version = image.template_version_id
    if (!labels.has(version)) labels.set(version, new Map())
    labels.get(version)!.set(image.environment, image.label)
  }
  const privateRevisions = new Set(catalog?.items.filter(i => i.kind === 'personal' && i.pin_version).map(i => i.template_version_id))
  for (const item of data.workspaces ?? []) {
    if (item.owner_id !== owner || !item.latest_build) continue
    const result = snapshot(item, owner)
    result.personal = privateRevisions.has(result.version)
    result.environmentLabels = labels.get(result.version)
    entries.set(result.id, result)
  }
  return entries
}

export function matchedSnapshot(row: WorkspaceSummary, entries?: Map<string, Snapshot> | null) {
  const s = entries?.get(row.id)
  if (!s || s.owner !== row.owner_id || s.name !== row.name || row.status !== s.status ||
      (row.template_version_id && row.template_version_id !== s.version)) return undefined
  return s
}

async function current(api: UserApi, owner: string, seen: Snapshot, signal?: AbortSignal) {
  check(sameSiteCoder(api, owner) && owner === seen.owner && uuid(seen.id), session)
  const row = snapshot(await request<Official>('workspaces/' + seen.id, undefined, signal), owner)
  check(row.id === seen.id && row.name === seen.name && row.status === seen.status && row.build === seen.build &&
    row.version === seen.version && row.template === seen.template && row.slug === seen.slug &&
    row.activeVersion === seen.activeVersion && row.needsUpdate === seen.needsUpdate && row.outdated === seen.outdated)
  check(row.canChange, unsupported)
  return row
}

async function identity(api: UserApi, owner: string, signal?: AbortSignal) {
  check(sameSiteCoder(api, owner), session)
  const [who, me, csrf] = await Promise.all([
    request<{ id: string }>('users/me', undefined, signal), api.getMe(), coderCsrfToken(signal),
  ])
  check(who.id === owner && me.subject.coder_user_id === owner && me.subject.status === 'active' && csrf, session)
  return { me, csrf }
}

export function nameProblem(name: string) {
  if (!name) return '请填写工作区名称。'
  if (name.length > 32) return '名称最多 32 个字符。'
  if (!/^[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*$/.test(name)) return '用英文或数字命名，单词之间可用短横线。'
  return ''
}

export function checkSize(cpu: string, memory: string, me: Me): { message: string; occupied?: boolean } {
  if (!validSize(cpu) || !validSize(memory)) return { message: 'CPU 和内存请填正数，最多三位小数。' }
  const { cpu_millicores: cores, memory_bytes: bytes } = workspaceUnits(cpu, memory)
  if (cores > 64000 || bytes > 1024 * GiB) return { message: '单个工作区最多使用 64 核 CPU 和 1024 GiB 内存。' }
  if (!hasReadyHome(me.home)) return { message: '个人盘尚未就绪。' }
  if (me.usage.usage_source === 'unknown') return { message: '暂时无法确认可用额度。' }
  const available = me.usage.effective
  if (available.workspaces == null || available.memory_bytes == null || available.cpu_millicores == null)
    return { message: '暂时无法确认可用额度。' }
  const used = me.usage.usage
  const fits = cores <= available.cpu_millicores + (used.cpu_millicores ?? 0) &&
    bytes <= available.memory_bytes + (used.memory_bytes ?? 0)
  const occupied = fits && (used.workspaces ?? 0) > 0
  if (available.workspaces < 1) return { message: '同时运行的工作区数量已达上限。', occupied }
  if (cores > available.cpu_millicores || bytes > available.memory_bytes) {
    const missing = [cores > available.cpu_millicores && 'CPU', bytes > available.memory_bytes && '内存'].filter(Boolean)
    return { message: missing.join('、') + ' 不足，请调整规格' + (occupied ? '或停止不用的工作区。' : '。'), occupied }
  }
  return { message: '' }
}

export function specProblem(cpu: string, memory: string, me: Me) {
  return checkSize(cpu, memory, me).message
}

// Coder applies a new TTL on the next start. Editing only a stopped GPU
// workspace avoids implying that saving this will stop a running process.
export async function saveGpuSchedule(api: UserApi, owner: string, seen: Snapshot, hours: number, signal?: AbortSignal) {
  check(seen.owner === owner && isGpuTemplate(seen.slug) && seen.status === 'stopped' &&
    seen.canChange && !seen.personal && seen.ttlMs !== undefined && uuid(seen.template), unsupported)
  check(hours === 0 || autoStopOptions.some(n => n === hours), '请选择有效的自动停止时间。')
  const { csrf } = await identity(api, owner, signal)
  const tpl = await request<{ id: string; name: string; active_version_id: string; allow_user_autostop: boolean }>(
    'templates/' + seen.template, undefined, signal)
  check(tpl.id === seen.template && tpl.name === seen.slug && tpl.active_version_id === seen.activeVersion, changed)
  check(tpl.allow_user_autostop === true, '这个模板暂不支持修改自动停止时间。')
  const before = await current(api, owner, seen, signal)
  check(before.ttlMs === seen.ttlMs, '自动停止时间已变化，请刷新后确认。')
  const ttl = hours * 3600000
  if (ttl === before.ttlMs) return
  await request<void>('workspaces/' + seen.id + '/ttl', { csrf, payload: { ttl_ms: ttl || null }, schedule: 'ttl' }, signal)
  const saved = await current(api, owner, seen, signal).catch(() => null)
  check(saved?.ttlMs === ttl, '未能确认自动停止时间，请刷新工作区列表核对。')
}

const hour = 3_600_000
export function extensionDeadline(row: Snapshot, now: number): number | null {
  if (!isGpuTemplate(row.slug) || row.status !== 'running' || row.personal || !row.canChange || !row.autoStopAt) return null
  const deadline = Date.parse(row.autoStopAt)
  if (!(deadline > now && deadline - now <= hour / 2)) return null
  if (row.maxStopAt && !(deadline + hour <= Date.parse(row.maxStopAt))) return null
  return deadline + hour
}

// Extending a running build is a separate operation from changing its next
// startup TTL. A stale tab must not overwrite a deadline extended elsewhere.
export async function extendGpuRun(api: UserApi, owner: string, seen: Snapshot, signal?: AbortSignal) {
  const deadline = extensionDeadline(seen, Date.now())
  check(deadline !== null && owner === seen.owner, changed)
  const { csrf } = await identity(api, owner, signal)
  const before = await current(api, owner, seen, signal)
  check(extensionDeadline(before, Date.now()) === deadline, '自动停止时间已变化，请刷新后确认。')
  await request<void>('workspaces/' + seen.id + '/extend',
    { csrf, payload: { deadline: new Date(deadline).toISOString() }, schedule: 'extend' }, signal)
  const saved = await current(api, owner, seen, signal).catch(() => null)
  check(saved?.autoStopAt && Date.parse(saved.autoStopAt) >= deadline, '尚未确认延长结果，请刷新工作区列表核对。')
}

export async function savedPlan(api: UserApi, owner: string, row: Snapshot, signal?: AbortSignal): Promise<StartPlan> {
  check(sameSiteCoder(api, owner) && owner === row.owner && uuid(row.build), session)
  const params = await request<{ name: string; value: string }[]>('workspacebuilds/' + row.build + '/parameters', undefined, signal)
  const fields = new Map(params.map(p => [p.name, p.value]))
  check(fields.size === params.length && params.every(p => typeof p.value === 'string'), unsupported)
  const cpu = fields.get('cpu') ?? ''
  const memory = (fields.get('memory') ?? '').replace(/Gi$/, '')
  const count = fields.get('gpu_count') ?? ''
  const host = fields.get('host') ?? 'auto'
  const typeId = fields.get('gpu_type_id') ?? ''
  const environment = fields.get('environment') ?? ''
  const personalId = fields.get('personal_image_id') ?? ''
  check((validSize(cpu) || /^[1-9]\d{0,5}m$/.test(cpu)) && validSize(memory) && /^(0|[1-9]\d*)$/.test(count), unsupported)
  check(environment && /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(host) && (!personalId || uuid(personalId)), unsupported)
  check(matchesWorkspaceHardware(row.slug, typeId, Number(count)), unsupported)
  return { cpu: cpu.endsWith('m') ? String(parseInt(cpu, 10) / 1000) : cpu, memory, count: Number(count), typeId, host, environment, personalId }
}

function matchingImage(items: WorkspaceImage[], slug: string, version: string, plan: StartPlan) {
  const matches = items.filter(i => i.template_slug === slug && i.template_version_id === version &&
    (plan.personalId ? i.kind === 'personal' && i.personal_image_id === plan.personalId && !!i.pin_version :
      (!i.kind || i.kind === 'official') && !i.personal_image_id && i.environment === plan.environment))
  const [image] = matches
  return matches.length === 1 && supportsPortalHardware(image, plan.typeId, plan.count) ? image : undefined
}

export function cpuNotebook(seen: Snapshot, plan: StartPlan, items: WorkspaceImage[]) {
  if (!isCpuTemplate(seen.slug) || seen.status !== 'stopped' || !seen.canChange || plan.count !== 0 || plan.typeId ||
      !!seen.personal !== !!plan.personalId || (plan.personalId && seen.needsUpdate)) return null
  const update = seen.outdated && !plan.personalId
  const image = matchingImage(items, seen.slug, update ? seen.activeVersion : seen.version, plan)
  return image?.pool === 'cpu' && image.jupyter === true ? { image, update } : null
}

async function approved(api: UserApi, slug: string, version: string, plan: StartPlan, template?: string, signal?: AbortSignal, notebook?: Snapshot) {
  check(uuid(version) && api.listWorkspaceImages && workspaceTemplate(slug), unsupported)
  const list = await api.listWorkspaceImages()
  const image = notebook ? cpuNotebook(notebook, plan, list.items)?.image
    : matchingImage(list.items, slug, version, plan)
  check(image && image.template_version_id === version, stale)
  const root = 'templateversions/' + version
  const info = await request<{ id: string; template_id: string; job: { status: string }; archived: boolean }>(root, undefined, signal)
  check(info.id === version && uuid(info.template_id) && (!template || template === info.template_id) &&
    !info.archived && info.job?.status === 'succeeded', stale)
  const published = await request<{ id: string; name: string; active_version_id: string; allow_user_autostop?: boolean }>('templates/' + info.template_id, undefined, signal)
  check(published.id === info.template_id && published.name === slug &&
    (plan.personalId || published.active_version_id === version), stale)
  // Most builds use auto. For an explicit pin, re-check the target version:
  // both the list of nodes and the version may have changed since the stop.
  if (plan.host !== 'auto') {
    const params = await request<{ name: string; type: string; options?: { value: string }[] }[]>(
      root + '/rich-parameters', undefined, signal)
    const hosts = params.filter(p => p.name === 'host')
    check(hosts.length === 1 && hosts[0].type === 'string' &&
      hosts[0].options?.filter(o => o.value === plan.host).length === 1,
    '原计算节点已不可用，请在 Coder 中更改节点。')
  }
  return published
}

async function allowStart(api: UserApi, me: Me, plan: StartPlan, workspaceId?: string) {
  const pool = plan.count ? 'gpu-standard' : 'cpu'
  const problem = specProblem(plan.cpu, plan.memory, me)
  check(!problem, problem)
  check(me.pools.some(item => item.id === pool && item.open), '这个资源池暂未开放。')
  if (plan.count) {
    const [auth, types] = await Promise.all([api.getGpuAuthorizations?.(), api.listGPUTypes?.()])
    const models = types?.items.filter(item => item.type_id === plan.typeId && item.tier === 'standard')
    const quota = gpuAllowance(me, pool, auth ?? null, workspaceId)
    check(quota.poolView?.pool === pool && quota.allowed && quota.remainingCards >= plan.count,
      'GPU 额度不足，请先释放显卡或申请临时额度。')
    check(models?.length === 1 && (singleNodeCards(models[0]) ?? 0) >= plan.count,
      '暂时没有足够的可用显卡，可改用排队的 GPU 任务。')
  }
}

function move(build: Build, id: string, owner: string, name: string, version: string, transition: 'start' | 'stop'): Move {
  check(uuid(build.id) && uuid(id) && build.workspace_id === id && build.workspace_owner_id === owner &&
    build.workspace_name === name && build.template_version_id === version && build.transition === transition, uncertain)
  return { build: build.id, id, name, owner, version, transition }
}

export async function changeWorkspace(api: UserApi, owner: string, seen: Snapshot, intent: Intent, signal?: AbortSignal, viewerPlan?: StartPlan) {
  check(intent === 'start' || intent === 'update' || intent === 'stop', unsupported)
  if (viewerPlan) {
    check(isCpuTemplate(seen.slug) && viewerPlan.count === 0 && !viewerPlan.typeId &&
      intent === (seen.outdated && !viewerPlan.personalId ? 'update' : 'start'), unsupported)
  }
  const { me, csrf } = await identity(api, owner, signal)
  check(seen.owner === owner && seen.status === (intent === 'stop' ? 'running' : 'stopped'))
  const transition = intent === 'stop' ? 'stop' : 'start'
  const version = intent === 'update' ? seen.activeVersion : seen.version
  if (transition === 'start') {
    check(intent === 'update' ? seen.outdated : !seen.needsUpdate)
    const plan = await savedPlan(api, owner, seen, signal)
    check(intent !== 'update' || !plan.personalId, '个人镜像工作区请在 Coder 中确认版本。')
    if (viewerPlan) check((Object.keys(plan) as Array<keyof StartPlan>).every(key => plan[key] === viewerPlan[key]))
    await Promise.all([approved(api, seen.slug, version, plan, seen.template, signal, viewerPlan && seen), allowStart(api, me, plan, seen.id)])
  }
  const latest = await current(api, owner, seen, signal)
  if (transition === 'start' && isGpuTemplate(latest.slug)) check(latest.ttlMs === seen.ttlMs, '自动停止时间已变化，请刷新后确认。')
  const payload = transition === 'stop' ? { transition } : { transition, template_version_id: version }
  const result = await request<Build>('workspaces/' + seen.id + '/builds', { csrf, payload }, signal)
  return move(result, seen.id, owner, seen.name, version, transition)
}

export { supportsPortalHardware }

export async function createWorkspace(api: UserApi, owner: string, spec: NewWorkspace, signal?: AbortSignal) {
  const { image, name, cpu, memory, typeId, count } = spec
  const hours = spec.autoStopHours ?? 0
  check(hours === 0 || (image.pool === 'gpu-standard' && autoStopOptions.some(n => hours === n)), '请选择有效的自动停止时间。')
  const personal = image.kind === 'personal'
  const problem = nameProblem(name)
  check(!problem, problem)
  check(personal ? uuid(image.personal_image_id) && image.pin_version && image.pool === 'cpu' : !image.personal_image_id, stale)
  check(supportsPortalHardware(image, typeId, count), unsupported)
  const { me, csrf } = await identity(api, owner, signal)
  const plan = { cpu, memory, typeId, count, environment: image.environment, host: 'auto', personalId: image.personal_image_id ?? '' }
  const [template] = await Promise.all([approved(api, image.template_slug, image.template_version_id, plan, undefined, signal), allowStart(api, me, plan)])
  check(!hours || template.allow_user_autostop === true, '这个模板暂不支持自动停止，请选择手动停止。')
  const values: Record<string, string> = { cpu, memory, gpu_count: String(count), host: 'auto', environment: image.environment }
  if (typeId) values.gpu_type_id = typeId
  if (personal) {
    const params = await request<{ name: string; default_value: string }[]>('templateversions/' + image.template_version_id + '/rich-parameters', undefined, signal)
    const base = params.find(q => q.name === 'environment')?.default_value
    check(base && params.some(q => q.name === 'personal_image_id'), stale)
    values.environment = base
    values.personal_image_id = plan.personalId
  }
  const payload = { name, template_version_id: image.template_version_id,
    ...(hours ? { ttl_ms: hours * 3600000 } : {}),
    rich_parameter_values: Object.entries(values).map(([name, value]) => ({ name, value })) }
  const created = await request<Official>('users/' + owner + '/workspaces', { csrf, payload }, signal)
  check(created.name === name && created.owner_id === owner && created.latest_build, uncertain)
  const result = move(created.latest_build, created.id, owner, name, image.template_version_id, 'start')
  // A successful create must never lead to a duplicate retry if the schedule was not echoed.
  if (hours && created.ttl_ms !== hours * 3600000) result.scheduleUnconfirmed = true
  return result
}

export type VersionBinding = {
  templateId: string
  versionId: string
  slug: string
  current: boolean
  environments: string[]
  counts: number[]
}

/** Read the same Coder version and parameters that students will actually receive. */
export async function lookupVersionBinding(version: string, signal?: AbortSignal): Promise<VersionBinding> {
  check(uuid(version), '请填写完整的 Coder 模板版本 ID')
  const root = 'templateversions/' + version
  const info = await request<{id:string;template_id:string;archived:boolean;job:{status:string}}>(root,undefined,signal)
  check(info.id === version && uuid(info.template_id) && !info.archived && info.job?.status === 'succeeded',
    '模板版本已归档或尚未构建成功')
  const [template, params] = await Promise.all([
    request<{id:string;name:string;active_version_id:string}>('templates/' + info.template_id,undefined,signal),
    request<{name:string;options?:{value:string}[];default_value:string}[]>(root + '/rich-parameters',undefined,signal),
  ])
  check(template.id === info.template_id && !!template.name?.trim() && Array.isArray(params),'无法核对模板')
  const options = (name:string) => {
    const param = params.find(p => p.name === name)
    const values = param?.options?.length ? param.options.map(opt=>opt.value) : param?.default_value ? [param.default_value] : []
    return [...new Set(values.filter(v => typeof v === 'string' && v.trim() !== ''))]
  }
  const environments = options('environment')
  check(environments.length, '模板没有可用的基础环境选项')
  const values = options('gpu_count')
  const counts = values.length ? values.map(Number).filter(n => Number.isSafeInteger(n) && n >= 0 && n <= 16) : [0]
  check(counts.length, '无法核对模板允许的显卡数量')
  return {templateId:template.id,versionId:version,slug:template.name,
    current:template.active_version_id===version,environments,counts:counts.sort((a,b)=>a-b)}
}
