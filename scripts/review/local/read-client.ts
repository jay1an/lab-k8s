// Keep the same request parser as the portal, with only a local fixture cookie.
import { LiveApi } from '../../../web/lab-portal/src/api/client'

const [base, workspace] = process.argv.slice(2)
if (new URL(base).hostname !== '127.0.0.1') throw Error('expected a local API')
const request = globalThis.fetch
globalThis.fetch = (input, init = {}) => {
  const headers = new Headers(init.headers)
  headers.set('Cookie', 'coder_session_token=' + process.env.LAB_PORTAL_LIVE_MEMBER_TOKEN)
  return request(input, { ...init, headers })
}
const api = new LiveApi(base)
await api.getResourceSnapshot()
const mine = await api.listMyWorkspaces()
if (!mine.items.some(item => item.id === workspace)) throw Error('missing fixture workspace')
await api.getWorkspaceConnections(workspace)
