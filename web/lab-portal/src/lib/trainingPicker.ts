import { trainingID } from '../api/training'
import { cloudFolderPickerUrl, type CloudFolderSource } from './cloudDrive'
import { exchangePath, literalArgs, showCommand, showScript, trainingPaths } from './trainingInput'
import type { TrainingDraft } from './trainingInput'

export type PickPurpose = 'project' | 'input'
type Ticket = { ticket: string; purpose: PickPurpose }
export type Folder = Ticket & {
  owner: string; path: string; script: string; requirements: boolean
  source?: 'projects' // An omitted source is the original exchange-only picker.
}
type Reply = Ticket | Folder
const channelName = (ticket: string) => 'lab.training.picker.' + ticket

function validReply(data: unknown): data is Reply {
  if (!data || typeof data !== 'object') return false
  const d = data as Partial<Folder>
  if (typeof d.ticket !== 'string' || !trainingID.test(d.ticket) ||
      (d.purpose !== 'project' && d.purpose !== 'input')) return false
  if (!('path' in d)) return Object.keys(d).length === 2 // user cancelled
  if (typeof d.owner !== 'string' || !trainingID.test(d.owner) ||
      typeof d.path !== 'string' || !exchangePath(d.path) ||
      typeof d.script !== 'string' || typeof d.requirements !== 'boolean') return false
  if ('source' in d && (d.source !== 'projects' || !exchangePath('projects/' + d.path))) return false
  if (Object.keys(d).length !== ('source' in d ? 7 : 6)) return false
  return !d.script || (d.purpose === 'project' && !d.script.includes('/') &&
    d.script.endsWith('.py') && exchangePath(d.script))
}

// A local, short-lived channel between two portal tabs. Nextcloud redirects
// back to the portal first. No opener access, stored form, or cross-site API.
export function pickFolder(purpose: PickPurpose, owner: string, source: CloudFolderSource,
  onFolder: (result: Folder) => void, onError: (text: string) => void) {
  const ticket = crypto.randomUUID()
  const url = cloudFolderPickerUrl(purpose, ticket, source)
  const channel = new BroadcastChannel(channelName(ticket))
  const ttl = 10 * 60_000
  const expires = Date.now() + ttl
  const timeout = window.setTimeout(close, ttl)
  function close() {
    window.clearTimeout(timeout)
    channel.onmessage = null
    channel.close()
  }
  channel.onmessage = ({ data }) => {
    if (Date.now() >= expires) return close()
    if (!validReply(data) || data.ticket !== ticket || data.purpose !== purpose) return
    const accepted = !('path' in data) || data.owner === owner
    channel.postMessage({ accepted })
    close()
    if (!accepted) onError('网盘和门户登录的账号不同，请用同一个账号重试。')
    else if ('path' in data) onFolder(data)
  }
  try {
    window.open(url, '_blank', 'noopener,noreferrer')
  } catch (e) {
    close()
    throw e
  }
  return close
}

// Run before login routing. Never put a path, an account ID or a script
// in the query string. A late return cannot create a new training draft.
export function returnFolder(root: HTMLElement) {
  if (location.pathname !== '/lab/training/new' || !location.hash.startsWith('#picked=')) return false
  const encoded = location.hash.slice('#picked='.length)
  history.replaceState(null, '', location.pathname)
  document.title = '选择文件夹'
  root.className = 'task-return'
  const expired = '这次选择已失效。请回到原来的任务页重新选择。'
  root.textContent = expired
  try {
    if (encoded.length > 4096) return true
    const reply: unknown = JSON.parse(decodeURIComponent(encoded))
    if (!validReply(reply)) return true
    const channel = new BroadcastChannel(channelName(reply.ticket))
    root.textContent = '正在返回任务页…'
    const timeout = window.setTimeout(() => {
      channel.close()
      root.textContent = expired
    }, 4500)
    channel.onmessage = ({ data }) => {
      if (typeof data?.accepted !== 'boolean') return
      window.clearTimeout(timeout)
      channel.close()
      root.textContent = !data.accepted ? '登录账号不同，请回到原来的任务页。'
        : 'path' in reply ? '已选好目录，回到原来的任务页即可继续。' : '已取消选择。'
      window.close()
    }
    channel.postMessage(reply)
  } catch {
    root.textContent = expired
  }
  return true
}

export function folderChanges(draft: TrainingDraft, folder: Folder, user: string): Partial<TrainingDraft> {
  const home = folder.source === 'projects'
  const base = home ? 'home' : 'exchange'
  const path = home ? 'projects/' + folder.path : folder.path
  if (folder.purpose === 'input') {
    if (draft.projectBase === base && draft.project.trim()) {
      // Normalize ~/, /home/<user>/ and /exchange/ exactly as submission does.
      let project = ''
      try { project = trainingPaths({ ...draft, input: '' }, user).project } catch { /* still editing */ }
      if (project && path.startsWith(project + '/')) {
        return { inputBase: 'project', input: path.slice(project.length + 1) }
      }
    }
    return { inputBase: base, input: path }
  }
  const changes: Partial<TrainingDraft> = { projectBase: base, project: path }
  if (folder.script) {
    const args = draft.command.trim() ? literalArgs(draft.command).slice(1) : []
    const format = draft.launcher === 'torchrun' ? showScript : showCommand
    changes.command = format({ script: folder.script, args })
  }
  return changes
}
