import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  changeWorkspace, checkSize, cpuNotebook, createWorkspace, listSnapshots, matchedSnapshot, nameProblem, sameSiteCoder, savedPlan, saveGpuSchedule, specProblem, extensionDeadline, extendGpuRun,
} from '../api/coderWorkspaces'
import type { NewWorkspace } from '../api/coderWorkspaces'
import type { PortalApi } from '../api/client'
import type { WorkspaceImage } from '../api/environments'
import type { Me } from '../api/types'
import type { WorkspaceSummary } from '../api/resources-types'
import sample from '../fixtures/me/me-basic.json'
import { workspaceGrant } from './workspaceGrant'
import { poolAccess } from '../lib/pool_access'
import { poolFromQuery } from '../lib/workspace_catalog'

const id = (i: number) => `aaaaaaaa-a111-4000-abab-${String(i).padStart(12, '0')}`
const owner = sample.subject.coder_user_id
const name = 'sample'
const image: WorkspaceImage = {
  template_slug: 'lab-cpu-small', template_version_id: id(2), pool: 'cpu', environment: 'cpu-dev-diagnostics-r26',
  label: 'JupyterLab', default: true, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0,
}
const spec: NewWorkspace = { name, cpu: '1', memory: '2', image, count: 0, typeId: '' }
const config = { cpu: '1', memory: '2', gpu_count: '0', host: 'auto', environment: image.environment }
const build = {
  id: id(4), status: 'stopped', job: { status: 'succeeded' }, transition: 'stop',
  workspace_owner_id: owner, workspace_id: id(3), workspace_name: name, template_version_id: id(2),
}
const workspace = {
  id: id(3), name, owner_id: owner, latest_build: build, template_id: id(1), template_name: image.template_slug,
  template_active_version_id: id(2), automatic_updates: 'never', outdated: false,
}

function harness() {
  const me = structuredClone(sample) as unknown as Me
  const log: Array<{ path: string; data: Record<string, any> }> = []
  const views: Record<string, unknown> = {
    'users/me': { id: owner },
    ['templateversions/' + id(2)]: { id: id(2), template_id: id(1), job: { status: 'succeeded' }, archived: false },
    ['templates/' + id(1)]: { id: id(1), name: image.template_slug, active_version_id: id(2) },
    'workspaces?q=owner:me&limit=100': { workspaces: [workspace] },
    ['workspaces/' + workspace.id]: workspace,
    ['workspacebuilds/' + build.id + '/parameters']: Object.entries(config).map(([name, value]) => ({ name, value })),
  }
  const api = {
    mode: 'live',
    getMe: vi.fn(async () => me),
    listGPUTypes: vi.fn(async () => ({ items: [] })),
    listWorkspaceImages: vi.fn(async () => ({ items: [image] })),
  } as const
  const writes = vi.fn((_url: string, payload: any): unknown => {
    const next = { ...build, transition: payload.transition ?? 'start', id: id(8), status: 'pending' }
    return payload.name ? { ...workspace, latest_build: next } : next
  })
  const fetcher = vi.fn(async (path: string, init: RequestInit) => {
    expect(init.redirect).toBe('error')
    expect(init.cache).toBe('no-store')
    expect(init.credentials).toBe('same-origin')
    if (path === '/') return new Response('<meta property="csrf-token" content="test-page-value">')
    const url = path.replace(/^\/api\/v2\//, '')
    if (init.method === 'GET') {
      if (!views[url]) throw new Error('unexpected path ' + url)
      return Response.json(views[url])
    }
    if (init.method === 'PUT') {
      if (url === 'workspaces/' + workspace.id + '/extend') {
        expect(new Headers(init.headers).get('X-CSRF-Token')).toBe('test-page-value')
        const data = JSON.parse(String(init.body))
        log.push({path, data})
        const target = views['workspaces/' + workspace.id] as typeof workspace
        if (!Object.isFrozen(target)) Object.assign(target.latest_build, {deadline:data.deadline})
        return Response.json({message:'ok'})
      }
      expect(url).toBe('workspaces/' + workspace.id + '/ttl')
      expect(new Headers(init.headers).get('X-CSRF-Token')).toBe('test-page-value')
      const data = JSON.parse(String(init.body))
      log.push({ path, data })
      const target = views['workspaces/' + workspace.id] as typeof workspace & { ttl_ms?: number }
      if (!Object.isFrozen(target)) target.ttl_ms = data.ttl_ms
      return new Response(null, { status: 204 })
    }
    expect(init.method).toEqual('POST')
    expect(new Headers(init.headers).get('X-CSRF-Token')).toBe('test-page-value')
    const data = JSON.parse(String(init.body))
    log.push({ data, path })
    return Response.json(writes(url, data), { status: 201 })
  })
  vi.stubGlobal('fetch', fetcher)
  return { api, me, log, fetcher, views, writes }
}

beforeEach(() => vi.stubGlobal('location', new URL('https://coder.example.invalid/lab/')))
afterEach(() => vi.unstubAllGlobals())

async function scheduled() {
  const context = harness()
  const stopped = { ...workspace, template_name: 'lab-gpu-t4', ttl_ms: 7200000 }
  const template = { id: id(1), name: 'lab-gpu-t4', active_version_id: id(2), allow_user_autostop: true }
  const { views, api } = context
  views['templates/'+id(1)] = template
  views['workspaces/'+workspace.id] = stopped
  views['workspaces?q=owner:me&limit=100'] = { workspaces: [stopped] }
  const read = async () => (await listSnapshots(api, owner)).get(workspace.id)!
  const row = await read()
  return { ...context, read, row, template, stopped }
}

describe('仅延长正在运行的 GPU 工作区', () => {
  async function active() {
    const ctx = await scheduled()
    const deadline = new Date(Date.now()+1200_000).toISOString()
    const running = { ...build, status:'running', transition:'start', deadline }
    ctx.stopped.latest_build = running
    return { ...ctx, running, seen:await ctx.read() }
  }
  it('只改变当次期限，回读确认，旧页面不能重复延长', async () => {
    const { seen, api, log, stopped } = await active()
    const after = Date.parse(seen.autoStopAt!) + 3600_000
    expect(extensionDeadline(seen,Date.now())).toBe(after)
    await extendGpuRun(api, owner, seen)
    expect(log).toEqual([{path:'/api/v2/workspaces/'+seen.id+'/extend', data:{deadline:new Date(after).toISOString()}}])
    expect(stopped.ttl_ms).toBe(7200_000)
    await expect(extendGpuRun(api,owner,seen)).rejects.toThrow(/变化/)
    expect(log).toHaveLength(1)
  })
  it('核对使用人、构建和最大时限，不自动续时', async () => {
    const { seen, log, api, running } = await active()
    expect(extensionDeadline({...seen,status:'stopped'}, Date.now())).toBeNull()
    expect(extensionDeadline({...seen,slug:'lab-cpu-small'}, Date.now())).toBeNull()
    expect(extensionDeadline({...seen,maxStopAt:seen.autoStopAt},Date.now())).toBeNull()
    expect(extensionDeadline(seen,Date.now()-3600_000)).toBeNull()
    expect(extensionDeadline(seen,Date.now()+3600_000)).toBeNull()
    await expect(extendGpuRun(api,id(77),seen)).rejects.toThrow()
    running.id = id(19)
    await expect(extendGpuRun(api,owner,seen)).rejects.toThrow(/变化/)
    expect(log).toHaveLength(0)
  })
  it('返回成功但截止时间不变时明确提示未确认', async () => {
    const { api, seen, log, stopped } = await active()
    Object.freeze(stopped)
    await expect(extendGpuRun(api,owner,seen)).rejects.toThrow(/未确认/)
    expect(log).toHaveLength(1)
  })
})

describe('已停止的 GPU 工作区自动停止计划', () => {
  it('保存后回读，原值不重复提交，取消自动停止使用 null', async () => {
    const { api, log, row, read } = await scheduled()
    expect(row.ttlMs).toBe(7200000)
    await saveGpuSchedule(api, owner, row, 2)
    expect(log).toEqual([])
    await saveGpuSchedule(api, owner, row, 4)
    expect((await read()).ttlMs).toBe(14400000)
    await saveGpuSchedule(api, owner, await read(), 0)
    expect((await read()).ttlMs).toBe(0)
    expect(log.map(e => e.data)).toEqual([{ ttl_ms:14400000 },{ ttl_ms:null }])
  })
  it('不改正在运行、他人、CPU、切换过模板或不允许修改的工作区', async () => {
    const { api, log, row, template, stopped } = await scheduled()
    for (const bad of [{ status:'running' },{ owner:id(8) },{ slug:'lab-cpu-small' },{ canChange:false },
      { personal:true },{ ttlMs:undefined },{ activeVersion:id(5) }]) {
      await expect(saveGpuSchedule(api,owner,{ ...row, ...bad },4)).rejects.toThrow()
    }
    for (const n of [-1,0.1,20,NaN]) await expect(saveGpuSchedule(api,owner,row,n)).rejects.toThrow()
    template.allow_user_autostop=false
    await expect(saveGpuSchedule(api,owner,row,4)).rejects.toThrow(/模板/)
    template.allow_user_autostop=true
    stopped.ttl_ms=3600000
    await expect(saveGpuSchedule(api,owner,row,4)).rejects.toThrow(/变化/)
    expect(log).toEqual([])
  })
  it('服务端没有回显已保存的值，提示核对且不重复写入', async () => {
    const { api, log, row, stopped } = await scheduled()
    Object.freeze(stopped)
    await expect(saveGpuSchedule(api,owner,row,4)).rejects.toThrow(/未能确认/)
    expect(log).toHaveLength(1)
  })
})

describe('R59 工作区操作', () => {
  it('默认 CPU，明确选 GPU 才分配显卡', () => {
    expect(poolFromQuery(null)).toBe('cpu')
    expect(poolFromQuery('other')).toBe('cpu')
    expect(poolFromQuery('gpu-standard')).toBe('gpu-standard')
  })
  it('基础整卡直接可用，同时遵守停用与资源池关闭', () => {
    const { me } = harness()
    me.usage.limits.gpu_standard = 1
    const pool = me.pools.find(p => p.id === 'gpu-standard')!
    pool.requires_approval_for = ['basic']
    expect(poolAccess(me, 'gpu-standard')).toEqual({ allowed: true, kind: 'direct' })
    pool.open = false
    expect(poolAccess(me, 'gpu-standard').allowed).toBe(false)
    pool.open = true
    me.subject.status = 'suspended'
    expect(poolAccess(me, 'gpu-standard').allowed).toBe(false)
  })
  it('只允许使用配置的同源站点和正式账号', async () => {
    const { api, fetcher } = harness()
    expect(sameSiteCoder({ mode: 'fixture' }, owner)).toBe(false)
    vi.stubGlobal('location', new URL('https://preview.example.invalid/'))
    expect((await listSnapshots(api, owner)).size).toBe(0)
    await expect(createWorkspace(api, owner, spec)).rejects.toThrow(/账号/)
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('本人自选规格，只发一次创建请求，版本与环境准确', async () => {
    const { api, log } = harness()
    expect(log).toHaveLength(0)
    const result = await createWorkspace(api, owner, spec)
    expect(result.id).toBe(workspace.id)
    expect(log).toEqual([{ path: '/api/v2/users/' + owner + '/workspaces',
      data: { name, template_version_id: id(2), rich_parameter_values: Object.entries(config).map(([name, value]) => ({ name, value })) } }])
  })
  it('不提交过期目录或切换账号前留下的操作', async () => {
    const { api, views, log } = harness()
    api.listWorkspaceImages.mockResolvedValueOnce({ items: [{ ...image, template_version_id: id(8) }] })
    await expect(createWorkspace(api, owner, spec)).rejects.toThrow(/基础环境/)
    views['users/me'] = { id: id(7) }
    await expect(createWorkspace(api, owner, spec)).rejects.toThrow(/账号/)
    expect(log).toHaveLength(0)
  })
  it('仅在已使用的资源可弥补缺口时提供停止入口', () => {
    const { me } = harness()
    Object.assign(me.usage.effective, { cpu_millicores: 0, memory_bytes: 2 ** 30 })
    Object.assign(me.usage.usage, { cpu_millicores: 1000, memory_bytes: 2 ** 30, workspaces: 1 })
    expect(checkSize('1','2',me)).toEqual({message: expect.stringContaining('CPU、内存'), occupied: true})
    expect(checkSize('1','3',me).occupied).toBe(false)
    expect(checkSize('2','1',me).occupied).toBe(false)
    expect(checkSize('0','2',me).occupied).toBeFalsy()
    me.usage.usage.workspaces = 0
    expect(checkSize('1','2',me).occupied).toBe(false)
  })
  it('超出当前额度、无可信用量或无个人盘都不启动', async () => {
    const { api, me, log } = harness()
    expect(nameProblem('bad name')).toBeTruthy()
    expect(nameProblem('dev-091')).toBe('')
    expect(specProblem('1.0001', '2', me)).toBeTruthy()
    await expect(createWorkspace(api, owner, { ...spec, memory: '999' })).rejects.toThrow(/不足/)
    me.home.quota.configured = false
    await expect(createWorkspace(api, owner, spec)).rejects.toThrow(/个人盘/)
    me.home.quota.configured = true
    me.usage.usage_source = 'unknown'
    await expect(createWorkspace(api, owner, spec)).rejects.toThrow(/额度/)
    expect(log).toHaveLength(0)
  })
  function gpuHarness() {
    const { api, views, log, writes, me } = harness()
    me.usage.limits.gpu_standard = 2
    const gpu: WorkspaceImage = { ...image, template_slug: 'lab-gpu-t4', pool: 'gpu-standard', gpu_type_ids: ['tesla-t4-16gb'], max_gpu_cards: 2 }
    api.listWorkspaceImages.mockResolvedValue({ items: [gpu] })
    views['templates/' + id(1)] = { id: id(1), name: gpu.template_slug, active_version_id: id(2) }
    const pilot = { ...api, listGPUTypes: async () => ({ items: [{ type_id: 'tesla-t4-16gb', tier: 'standard',
      available: 4, max_single_node: 2, capacity_known: true, schedulable: true, mixed_card_node: false, whole_card: true }] }),
      getGpuAuthorizations: async () => ({ pools: { 'gpu-standard': {
        pool: 'gpu-standard', base_cards: 2, account_limit_cards: 2,
        account_used_cards: 0, account_reserved_cards: 0, remaining_cards: 1,
      } } }),
    } as unknown as PortalApi
    const task = { ...spec, typeId: 'tesla-t4-16gb', image: gpu }
    return { pilot, task, views, log, writes }
  }
  it('限定工作区的授权只能重启原工作区，不能用于新建或启动其他工作区', async () => {
    const { pilot, task, views, log } = gpuHarness()
    const me = await pilot.getMe()
    me.usage.limits.gpu_standard = 0
    const grant = workspaceGrant({ workspace_id: id(77) })
    me.grants = [grant]
    const authorization = await pilot.getGpuAuthorizations!()
    Object.assign(authorization.pools!['gpu-standard'], {
      base_cards: 0, account_limit_cards: 0, extra_cards: 1, effective_limit_cards: 1,
    })
    pilot.getGpuAuthorizations = async () => authorization
    const row = { ...workspace, template_name: task.image.template_slug }
    views['workspaces?q=owner:me&limit=100'] = { workspaces: [row] }
    views['workspaces/' + row.id] = row
    const params = { ...config, gpu_type_id: task.typeId, gpu_count: '1' }
    views['workspacebuilds/' + build.id + '/parameters'] = Object.entries(params).map(([name, value]) => ({ name, value }))
    const snapshot = (await listSnapshots(pilot, owner)).get(row.id)!
    await expect(changeWorkspace(pilot, owner, snapshot, 'start')).rejects.toThrow(/GPU 额度/)
    grant.workspace_id = row.id
    await expect(createWorkspace(pilot, owner, { ...task, count: 1 })).rejects.toThrow(/GPU 额度/)
    expect(log).toHaveLength(0)
    await changeWorkspace(pilot, owner, snapshot, 'start')
    expect(log.map(entry => entry.path)).toEqual(['/api/v2/workspaces/' + row.id + '/builds'])
  })

  it('调整额度或占用后，提交时再次扣除已用和预留显卡', async () => {
    const { pilot, task, log } = gpuHarness()
    const current = await pilot.getGpuAuthorizations!()
    const pool = current.pools!['gpu-standard']
    Object.assign(pool, { account_used_cards: 1, account_reserved_cards: 1, remaining_cards: 2 })
    pilot.getGpuAuthorizations = async () => current
    await expect(createWorkspace(pilot, owner, { ...task, count: 1 })).rejects.toThrow(/额度/)
    pool.account_reserved_cards = -1
    await expect(createWorkspace(pilot, owner, { ...task, count: 1 })).rejects.toThrow(/额度/)
    expect(log).toHaveLength(0)
  })
  it('同一版本的资源型号或可选镜像有冲突时不提交', async () => {
    const { pilot, task, log } = gpuHarness()
    const { items } = await pilot.listGPUTypes!()
    const prev = pilot.listGPUTypes!
    pilot.listGPUTypes = async () => ({ items: [...items, ...items] })
    await expect(createWorkspace(pilot, owner, { ...task, count: 1 })).rejects.toThrow(/可用显卡/)
    pilot.listGPUTypes = prev
    pilot.listWorkspaceImages = async () => ({ items: [task.image, { ...task.image, max_gpu_cards: 0 }] })
    await expect(createWorkspace(pilot, owner, { ...task, count: 1 })).rejects.toThrow(/基础环境/)
    expect(log).toHaveLength(0)
  })
  it('已指定节点的工作区不能静默切换节点，需核对目标版本', async () => {
    const { api, views, log } = harness()
    const row = (await listSnapshots(api, owner)).get(workspace.id)!
    const rich = 'templateversions/' + id(2) + '/rich-parameters'
    const params = 'workspacebuilds/' + build.id + '/parameters'
    views[params] = Object.entries({ ...config, host: 'node-3' }).map(([name, value]) => ({ name, value }))
    views[rich] = [{ name: 'host', type: 'string', options: [{ value: 'auto' }] }]
    await expect(changeWorkspace(api, owner, row, 'start')).rejects.toThrow(/原计算节点/)
    expect(log).toHaveLength(0)
    views[rich] = [{ name: 'host', type: 'string', options: [{ value: 'auto' }, { value: 'node-3' }] }]
    await changeWorkspace(api, owner, row, 'start')
    expect(log[0].data).toEqual({ transition: 'start', template_version_id: id(2) })
  })
  it('保存的显卡张数应是模板允许的标准整数，不能按名称猜型号', async () => {
    const { api, views, row } = await scheduled()
    const key = 'workspacebuilds/' + build.id + '/parameters'
    const setCount = (gpu_count: string) => {
      const values = { ...config, gpu_type_id: 'tesla-t4-16gb', gpu_count }
      views[key] = Object.entries(values).map(([name, value]) => ({ name, value }))
    }
    for (const count of ['01', '2e0', '-1', '0', '3', '2.0', '1 ']) {
      setCount(count)
      await expect(savedPlan(api, owner, row)).rejects.toThrow(/配置/)
    }
    setCount('2')
    expect((await savedPlan(api, owner, row)).count).toBe(2)
    await expect(savedPlan(api, owner, { ...row, slug: 'other' })).rejects.toThrow(/配置/)
  })
  it('显卡额度变化时拒绝启动，即便集群总量充足', async () => {
    const { pilot, task, log } = gpuHarness()
    await expect(createWorkspace(pilot, owner, { ...task, count: 2 })).rejects.toThrow(/GPU 额度/)
    expect(log).toHaveLength(0)
    await createWorkspace(pilot, owner, { ...task, count: 1 })
    expect(log[0].data).not.toHaveProperty('ttl_ms')
    expect(log[0].data.rich_parameter_values).toContainEqual({ name: 'gpu_count', value: '1' })
    expect(log[0].data.rich_parameter_values).toContainEqual({ name: 'gpu_type_id', value: 'tesla-t4-16gb' })
  })
  it('提交前重新核对单机余量，不能将两台机器各空一张合成双卡工作区', async () => {
    const { pilot, task, log } = gpuHarness()
    const types = await pilot.listGPUTypes!()
    const quota = await pilot.getGpuAuthorizations!()
    quota.pools!['gpu-standard'].remaining_cards = 2
    pilot.getGpuAuthorizations = async () => quota
    pilot.listGPUTypes = async () => types
    const pick = { ...task, count: 2 }
    types.items[0].max_single_node = 1
    await expect(createWorkspace(pilot, owner, pick)).rejects.toThrow(/可用显卡/)
    types.items[0].max_single_node = 2
    types.items[0].capacity_known = false
    await expect(createWorkspace(pilot, owner, pick)).rejects.toThrow(/可用显卡/)
    expect(log).toHaveLength(0)
    types.items[0].capacity_known = true
    await createWorkspace(pilot, owner, pick)
    expect(log).toHaveLength(1)
    expect(log[0].data.rich_parameter_values).toContainEqual({ name: 'gpu_count', value: '2' })
  })
  it('自动停止须本人选择且模板允许，拒绝错误时长和非 GPU 模板', async () => {
    const { pilot, task, views, log, writes } = gpuHarness()
    const pick = { ...task, count: 1, autoStopHours: 2 }
    await expect(createWorkspace(pilot, owner, pick)).rejects.toThrow(/模板暂不支持/)
    Object.assign(views['templates/' + id(1)] as object, { allow_user_autostop: true })
    for (const autoStopHours of [-1, 0.1, 9, NaN]) {
      await expect(createWorkspace(pilot, owner, { ...pick, autoStopHours })).rejects.toThrow(/有效的自动停止/)
    }
    await expect(createWorkspace(pilot, owner, { ...spec, autoStopHours: 1 })).rejects.toThrow(/有效的自动停止/)
    expect(log).toHaveLength(0)
    const result = await createWorkspace(pilot, owner, pick)
    expect(result.scheduleUnconfirmed).toBe(true)
    expect(log).toHaveLength(1)
    expect(log[0].data.ttl_ms).toBe(7_200_000)
    writes.mockReturnValueOnce({ ...workspace, latest_build: { ...build, transition: 'start' }, ttl_ms: 7_200_000 })
    expect((await createWorkspace(pilot, owner, pick)).scheduleUnconfirmed).toBeUndefined()
  })
  it('只有运行中且带有有效截止时间的工作区显示预计停止', async () => {
    const { api, views } = harness()
    const deadline = '2026-12-24T16:40:10Z'
    const asOf = async (status: string, date: string) => {
      views['workspaces?q=owner:me&limit=100'] = { workspaces: [{ ...workspace, latest_build: { ...build, status, deadline: date } }] }
      return (await listSnapshots(api, owner)).get(workspace.id)?.autoStopAt
    }
    expect(await asOf('running', deadline)).toBe(deadline)
    expect(await asOf('running', '0001-01-01T00:00:00Z')).toBeUndefined()
    expect(await asOf('stopped', deadline)).toBeUndefined()
    expect(await asOf('running', 'invalid-date')).toBeUndefined()
  })
  it('清单只匹配本人同名同状态构建，迟到的停止请求不生效', async () => {
    const { api, views, log } = harness()
    const catalog = await listSnapshots(api, owner)
    const matched = matchedSnapshot({ ...workspace, status: 'stopped' } as unknown as WorkspaceSummary, catalog)!
    expect(matched.build).toEqual(build.id)
    expect(matchedSnapshot({ ...workspace, owner_id: id(5), status: 'stopped' } as unknown as WorkspaceSummary, catalog)).toBeUndefined()
    await expect(changeWorkspace(api, owner, matched, 'stop')).rejects.toThrow(/变化/)
    views['workspaces/' + workspace.id] = { ...workspace, latest_build: { ...build, id: id(9) } }
    await expect(changeWorkspace(api, owner, matched, 'start')).rejects.toThrow(/变化/)
    expect(log).toHaveLength(0)
  })
  it('更新只能由明确的更新操作发起，停止不修改模板', async () => {
    const { api, views, log } = harness()
    const old = { ...workspace, outdated: true, automatic_updates: 'always', latest_build: { ...build, template_version_id: id(5) } }
    views['workspaces/' + workspace.id] = old
    views['workspaces?q=owner:me&limit=100'] = { workspaces: [old] }
    const row = (await listSnapshots(api, owner)).get(workspace.id)!
    await expect(changeWorkspace(api, owner, row, 'start')).rejects.toThrow(/变化/)
    expect(log).toHaveLength(0)
    await changeWorkspace(api, owner, row, 'update')
    expect(log[0].data).toEqual({ transition: 'start', template_version_id: id(2) })
    views['workspaces/' + workspace.id] = { ...workspace, latest_build: { ...build, transition: 'start', status: 'running' } }
    views['workspaces?q=owner:me&limit=100'] = { workspaces: [views['workspaces/' + workspace.id]] }
    await changeWorkspace(api, owner, (await listSnapshots(api, owner)).get(workspace.id)!, 'stop')
    expect(log[1].data).toEqual({ transition: 'stop' })
  })
  it('提交后响应不明时不自动重复提交', async () => {
    const { api, log, writes } = harness()
    writes.mockImplementation(() => { throw new Error('lost response') })
    await expect(createWorkspace(api, owner, spec)).rejects.toThrow(/刷新工作区列表/)
    expect(log).toHaveLength(1)
  })
  it('打开输出只可确认启动原 CPU 工作区，拒绝变更的规格或缺少 JupyterLab 的镜像', async () => {
    const { api, log } = harness()
    const row = (await listSnapshots(api, owner)).get(workspace.id)!
    const spec = await savedPlan(api, owner, row)
    expect(cpuNotebook(row, spec, [image])).toEqual({ image, update: false })
    expect(cpuNotebook({ ...row, slug: 'lab-gpu-t4' }, spec, [image])).toBeNull()
    expect(cpuNotebook(row, { ...spec, count: 1 }, [image])).toBeNull()
    expect(cpuNotebook(row, spec, [{ ...image, pool: 'gpu-standard' }])).toBeNull()
    expect(cpuNotebook(row, spec, [{ ...image, jupyter: false }])).toBeNull()
    await expect(changeWorkspace(api, owner, row, 'stop', undefined, spec)).rejects.toThrow()
    await expect(changeWorkspace(api, owner, row, 'start', undefined, { ...spec, memory: '6' })).rejects.toThrow()
    api.listWorkspaceImages.mockResolvedValueOnce({ items: [{ ...image, jupyter: false }] })
    await expect(changeWorkspace(api, owner, row, 'start', undefined, spec)).rejects.toThrow()
    expect(log).toHaveLength(0)
    await changeWorkspace(api, owner, row, 'start', undefined, spec)
    expect(log).toEqual([{ path: '/api/v2/workspaces/'+workspace.id+'/builds',
      data: { transition: 'start', template_version_id: image.template_version_id } }])
  })
  it('旧版 CPU 须确认更新，个人镜像只按本人仍可用的指定版本启动', async () => {
    const { api, log } = harness()
    const row = (await listSnapshots(api, owner)).get(workspace.id)!
    const spec = await savedPlan(api, owner, row)
    const old = { ...row, outdated: true, version: id(6) }
    expect(cpuNotebook(old, spec, [image])?.update).toBe(true)
    await expect(changeWorkspace(api, owner, old, 'start', undefined, spec)).rejects.toThrow()
    const pin = { ...image, kind: 'personal' as const, personal_image_id: id(8), template_version_id: old.version, pin_version: true }
    const pinned = { ...old, personal: true }
    const original = { ...spec, personalId: id(8) }
    expect(cpuNotebook(pinned, original, [pin])?.update).toBe(false)
    expect(cpuNotebook(pinned, original, [image])).toBeNull()
    expect(cpuNotebook({ ...pinned, needsUpdate: true }, original, [pin])).toBeNull()
    expect(cpuNotebook(pinned, { ...original, personalId: id(4) }, [pin])).toBeNull()
    await expect(changeWorkspace(api, owner, pinned, 'update', undefined, original)).rejects.toThrow()
    expect(log).toHaveLength(0)
  })
})
