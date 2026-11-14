// @vitest-environment node
//
// 三条新公开 GET 的真实 HTTP 回归。默认跳过；由统筹/联调在真实
// W1 Resources + Policy/隔离 PG + W3 reader 栈上运行：
//
//   LAB_PORTAL_LIVE_JOINT_BASE=http://127.0.0.1:<port>/api/v2/lab/platform \
//   LAB_PORTAL_LIVE_MEMBER_TOKEN=... LAB_PORTAL_LIVE_ADMIN_TOKEN=... \
//   LAB_PORTAL_LIVE_ADVANCED_TOKEN=... \
//   LAB_PORTAL_LIVE_OTHER_WORKSPACE=<uuid> \
//   LAB_PORTAL_LIVE_STOPPED_WORKSPACE=<uuid> \
//   npx vitest run src/tests/live-resources.integration.test.ts
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { LiveApi } from '../api/client'
import type { ApiError } from '../api/client'
import type { LinkPolicy } from '../lib/linkPolicy'
import { safeCoderHref } from '../lib/safeLink'

const base = process.env.LAB_PORTAL_LIVE_JOINT_BASE ?? ''
const memberToken = process.env.LAB_PORTAL_LIVE_MEMBER_TOKEN ?? ''
const adminToken = process.env.LAB_PORTAL_LIVE_ADMIN_TOKEN ?? ''
const advancedToken = process.env.LAB_PORTAL_LIVE_ADVANCED_TOKEN ?? ''
const otherWorkspace = process.env.LAB_PORTAL_LIVE_OTHER_WORKSPACE ?? ''
const stoppedWorkspace = process.env.LAB_PORTAL_LIVE_STOPPED_WORKSPACE ?? ''
const enabled = Boolean(base && memberToken && adminToken && advancedToken)

const session = { token: memberToken }
let realFetch: typeof fetch
let api: LiveApi
let workspaceId = ''
let coderUrl = ''

const policy: LinkPolicy = {
  accessUrl: process.env.LAB_PORTAL_LIVE_ACCESS_URL ?? 'https://coder.lab.internal',
  appHostname: process.env.LAB_PORTAL_LIVE_APP_HOSTNAME ?? '*.apps.lab.internal',
}

function installCookieFetch(): void {
  realFetch = globalThis.fetch
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const headers = new Headers(init?.headers)
    if (session.token) headers.set('Cookie', `coder_session_token=${session.token}`)
    return realFetch(input, { ...init, headers })
  }) as typeof fetch
}

describe.skipIf(!enabled)('真实资源与连接公开接口（v1.2）', () => {
  beforeAll(async () => {
    installCookieFetch()
    api = new LiveApi(base)
    session.token = memberToken
    const me = await api.getMe()
    api.setCsrfToken(me.csrf_token)
    expect(me.subject.is_admin).toBe(false)
  })

  afterAll(() => {
    if (realFetch) globalThis.fetch = realFetch
  })

  it('资源快照返回完整节点、来源与逐卡数据', async () => {
    session.token = memberToken
    const snapshot = await api.getResourceSnapshot()
    expect(snapshot.summary.scope).toBe('compute')
    expect(Array.isArray(snapshot.nodes)).toBe(true)
    expect(snapshot.nodes.length).toBeGreaterThan(0)
    for (const node of snapshot.nodes) {
      expect(node.sources.inventory.status).toBeTruthy()
      expect(Array.isArray(node.gpu_devices)).toBe(true)
      expect(node.capacity.cpu_millis).toBeGreaterThanOrEqual(0)
    }
    const compute = snapshot.nodes.filter((node) => node.role === 'compute')
    expect(snapshot.summary.node_count).toBe(compute.length)
  })

  it('来源部分故障时资源请求仍成功，过期来源的数据为 null 或 unknown', async () => {
    session.token = memberToken
    const snapshot = await api.getResourceSnapshot()
    const degraded = Object.values(snapshot.sources).some((source) => source.status !== 'fresh')
    if (!degraded) return // 健康场景由上一测试覆盖，具体故障切换由统筹 harness 控制
    for (const node of snapshot.nodes) {
      if (node.sources.allocations.status !== 'fresh') {
        expect(node.allocated).toBeNull()
        expect(node.remaining).toBeNull()
      }
      if (node.sources.metrics.status !== 'fresh') {
        expect(node.usage).toBeNull()
      }
    }
  })

  it('工作区列表只返回本人，并支持 next_cursor', async () => {
    session.token = memberToken
    const me = await api.getMe()
    const page = await api.listMyWorkspaces({ limit: 20 })
    expect(page.next_cursor === null || typeof page.next_cursor === 'string').toBe(true)
    for (const workspace of page.items) {
      expect(workspace.owner_id).toBe(me.subject.coder_user_id)
      expect(safeCoderHref(workspace.coder_url, policy)).not.toBeNull()
    }
    if (page.items.length > 0) {
      workspaceId = page.items[0]!.id
      coderUrl = page.items[0]!.coder_url
    }
  })

  it('本人工作区六种连接唯一且目标安全', async () => {
    if (!workspaceId) return
    session.token = memberToken
    const connections = await api.getWorkspaceConnections(workspaceId)
    expect(connections.items).toHaveLength(6)
    expect(new Set(connections.items.map((item) => item.kind)).size).toBe(6)
    for (const item of connections.items) {
      expect(['terminal', 'jupyterlab', 'vscode_web', 'vscode_desktop', 'ssh', 'ports']).toContain(item.kind)
      if (item.href) expect(safeCoderHref(item.href, policy)).not.toBeNull()
      if (item.status === 'ready' && item.access_mode === 'direct') expect(item.href).not.toBeNull()
      if (item.status === 'stopped') expect(item.access_mode).toBe('none')
      if (item.kind === 'ssh' && item.command) expect(item.command).not.toMatch(/token|cookie|secret/i)
    }
  })

  it('其他用户的工作区返回 404', async () => {
    if (!otherWorkspace) return
    session.token = memberToken
    const error = (await api.getWorkspaceConnections(otherWorkspace).catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(404)
    expect(error.code).toBe('NOT_FOUND')
  })

  it('非法 cursor 返回 400 而不是 503', async () => {
    session.token = memberToken
    const error = (await api.listMyWorkspaces({ cursor: 'x' }).catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(400)
  })

  it('失效会话返回 401', async () => {
    session.token = 'invalid-session-token'
    const anonymous = new LiveApi(base)
    const error = (await anonymous.getResourceSnapshot().catch((reason: unknown) => reason)) as ApiError
    expect(error.status).toBe(401)
    session.token = memberToken
  })

  it('运行中到停止后连接不再 ready', async () => {
    if (!stoppedWorkspace) return
    session.token = memberToken
    const connections = await api.getWorkspaceConnections(stoppedWorkspace)
    expect(connections.workspace_status).toBe('stopped')
    expect(connections.items.every((item) => item.status !== 'ready')).toBe(true)
    expect(coderUrl).toBeTruthy()
  })
})
