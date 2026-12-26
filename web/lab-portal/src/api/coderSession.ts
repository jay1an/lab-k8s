// Same-origin Coder transport. Only workspace actions decide whether to submit
// a change. An interrupted write is never retried by this layer.
import { PORTAL_ENVIRONMENT } from '../lib/environment'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import type { PortalApi } from './client'

export const uuid = (value: unknown): value is string => typeof value === 'string' && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/.test(value)
export const changed = '工作区已变化，请刷新后再操作。'
export const uncertain = '未能确认操作结果，请先刷新工作区列表。'

export class WorkspaceProblem extends Error {}
export function check(value: unknown, msg = changed): asserts value {
  if (!value) throw new WorkspaceProblem(msg)
}
export function actionError(error: unknown) {
  return error instanceof WorkspaceProblem ? error.message : '暂时无法读取 Coder 信息，请稍后重试。'
}

export function sameSiteCoder(api: Pick<PortalApi, 'mode'>, owner: string) {
  const policy = resolveLinkPolicy(api.mode)
  return api.mode === 'live' && PORTAL_ENVIRONMENT === 'production' && uuid(owner) &&
    !!policy && location.protocol === 'https:' && location.origin === new URL(policy.accessUrl).origin
}

// Use Coder's read-only workspace events as a hint to re-read the Policy
// list. Neither access links nor workspace details come from this socket.
export function watchWorkspaceChange(api: Pick<PortalApi, 'mode'>, owner: string, id: string, changed: () => void) {
  if (!uuid(id) || !sameSiteCoder(api, owner) || typeof WebSocket !== 'function') return
  let socket: WebSocket
  try {
    socket = new WebSocket('wss://' + location.host + '/api/v2/workspaces/' + id + '/watch-ws')
  } catch {
    return
  }
  let previous = ''
  let pending = 0
  let next = 0
  let closed = false
  const stop = () => {
    if (closed) return
    closed = true
    window.clearTimeout(pending)
    socket.onmessage = socket.onclose = socket.onerror = null
    socket.close()
  }
  socket.onmessage = ({ data }) => {
    if (closed || typeof data !== 'string' || data.length > 1024 * 1024) return
    try {
      const event = JSON.parse(data)
      if (event?.type !== 'data') return
      const row = event.data
      const b = row?.latest_build
      if (row?.id !== id || row.owner_id !== owner || b?.workspace_id !== id || b.workspace_owner_id !== owner ||
          !uuid(b.id) || typeof b.status !== 'string') return
      const agents = b.resources?.flatMap((r: { agents?: { status: string; lifecycle_state: string }[] }) =>
        r.agents?.map(a => [a.status, a.lifecycle_state]) ?? [])
      const state = JSON.stringify([b.id, b.status, b.deadline, agents])
      if (previous === state) return
      previous = state
      if (!pending) {
        pending = window.setTimeout(() => {
          pending = 0
          next = Date.now() + 750
          if (!closed) changed()
        }, Math.max(90, next - Date.now()))
      }
    } catch {
      // Keep the normal refresh path for old servers or malformed events.
    }
  }
  socket.onclose = socket.onerror = stop
  return stop
}

// Coder's normal browser session and CSRF protection. No session keys, API tokens or write retries.
export async function request<T>(path: string, write?: { csrf: string; payload: object; schedule?: 'ttl' | 'extend' }, signal?: AbortSignal): Promise<T> {
  if (signal?.aborted) throw new WorkspaceProblem(changed)
  const headers = new Headers({ Accept: 'application/json' })
  if (write) {
    headers.set('Content-Type', 'application/json')
    headers.set('X-CSRF-Token', write.csrf)
  }
  const controller = new AbortController()
  const cancel = () => controller.abort()
  const timer = window.setTimeout(cancel, 15_000)
  signal?.addEventListener('abort', cancel, { once: true })
  try {
    if (signal?.aborted) throw new WorkspaceProblem(changed)
    const response = await fetch('/api/v2/' + path, {
      credentials: 'same-origin', redirect: 'error', cache: 'no-store', signal: controller.signal,
      headers, method: write?.schedule ? 'PUT' : write ? 'POST' : 'GET', body: write ? JSON.stringify(write.payload) : undefined,
    })
    if (response.status === 401) throw new WorkspaceProblem('登录已过期，请重新登录。')
    if (response.status === 403) throw new WorkspaceProblem('当前账号没有操作权限，请刷新后检查。')
    if (response.status === 409) throw new WorkspaceProblem(path.endsWith('/workspaces') ? '已存在同名工作区，请换个名称。' : changed)
    if (response.status === 400 || response.status === 422)
      throw new WorkspaceProblem(write?.schedule ? '无法保存自动停止时间，请刷新后核对设置。' : '配置未通过检查，请核对名称、规格和环境。')
    if (!response.ok) throw new WorkspaceProblem(write ? uncertain : '暂时无法读取 Coder 信息。')
    if (write?.schedule) {
      check(response.status === (write.schedule === 'ttl' ? 204 : 200), uncertain)
      return undefined as T
    }
    return await response.json() as T
  } catch (error) {
    if (write && !(error instanceof WorkspaceProblem)) throw new WorkspaceProblem(uncertain)
    throw error
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', cancel)
  }
}
