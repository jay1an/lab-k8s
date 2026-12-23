import type { TrainingSpec } from '../api/training'

export interface TrainingDraft {
  project: string
  command: string
  input: string
  inputBase: 'home' | 'project'
  requirements: boolean
  minutes: number
  cpu: number
  memory_gib: number
}

export const initialDraft: TrainingDraft = {
  project: '', command: 'python train.py', input: '', inputBase: 'home', requirements: false, minutes: 60, cpu: 1, memory_gib: 2,
}

const bytes = (s: string) => new TextEncoder().encode(s).length
const sensitive = /(?:^|[-_.])(?:password|passwd|token|secret|api[-_]?key|access[-_]?key|private[-_]?key)(?:$|[=:])/i
const controls = /\p{Cc}/u

// Split literal argv. No interpolation, executable lookup or shell expansion.
export function literalArgs(command: string): string[] {
  if (controls.test(command) || command.length > 9000) throw Error('请输入一行 Python 命令。')
  const parts: string[] = []
  let current = '', quote = '', escape = false, started = false
  for (const ch of command) {
    if (escape) {
      current += ch
      escape = false
    } else if (ch === '\\' && quote !== "'") {
      escape = true
    } else if (quote) {
      if (quote === ch) quote = ''
      else current += ch
    } else if (ch === '"' || ch === "'") {
      quote = ch
    } else if (/\s/.test(ch)) {
      if (started) parts.push(current)
      current = ''
      started = false
      continue
    } else if (';|&<>$`'.includes(ch)) {
      throw Error('这里只支持 Python 脚本和参数，不能运行 Shell 指令。')
    } else {
      current += ch
    }
    started = true
  }
  if (quote || escape) throw Error('命令的引号或反斜杠没有写完。')
  if (started) parts.push(current)
  if (['python', 'python3'].includes(parts[0])) parts.shift()
  const [entry, ...args] = parts
  if (!entry || !entry.endsWith('.py')) throw Error('请填写以 .py 结尾的脚本，例如 python train.py。')
  if (args.some(v => sensitive.test(v))) throw Error('请移除命令中的密码、令牌或密钥。')
  if (args.length > 64 || args.some(v => bytes(v) > 512) || bytes(args.join('')) > 4096) throw Error('参数过多或过长，请改用项目配置文件。')
  return parts
}

function relative(path: string, label: string, user?: string): string {
  let value = path.trim()
  for (const prefix of user ? ['~/', '$HOME/', '/home/' + user + '/'] : []) {
    if (value.startsWith(prefix)) { value = value.slice(prefix.length); break }
  }
  value = value.replace(/^(\.\/)+/, '').replace(/\/+$/, '')
  const parts = value.split('/')
  if (!value || bytes(value) > 384 || parts.length > 12 || parts[0].toLowerCase() === 'labruns'
    || parts.some(p => !p || p.trim() !== p || bytes(p) > 160 || /^[.\-~]/.test(p) || /[\\:]/.test(p) || controls.test(p))) {
    throw Error(label + (user ? '应是个人盘内的子目录，例如 projects/demo。' : '应位于项目目录内。'))
  }
  return value
}

// Both modes submit the existing Home-relative input path. The origin
// selector is local to the form, including drafts restored from a CLI link.
export function trainingPaths(d: TrainingDraft, user: string) {
  const project = relative(d.project, '项目目录', user)
  if (!d.input.trim()) return { project, input: '', nested: '' }
  let value = d.input.trim()
  if (d.inputBase === 'project') {
    value = value.replace(/^(\.\/)+/, '')
    if (!value || /^(?:\/|~|\$HOME(?:\/|$))/.test(value)) {
      throw Error('请填写项目下的文件夹，例如 data/train。')
    }
    value = project + '/' + value
  }
  const input = relative(value, '数据目录', user)
  return { project, input, nested: input.startsWith(project + '/') ? input.slice(project.length + 1) : '' }
}

export function trainingSpec(d: TrainingDraft, user: string): TrainingSpec {
  const { project, input, nested } = trainingPaths(d, user)
  const [script, ...args] = literalArgs(d.command)
  const entry = relative(script, '脚本')
  if (nested && (entry === nested || entry.startsWith(nested + '/'))) {
    throw Error('运行脚本在只读数据目录内。请把脚本放在数据目录外，或重新选择数据目录。')
  }
  for (const [value, min, max, label] of [[d.cpu, 1, 8, 'CPU 核数'], [d.memory_gib, 2, 32, '内存'], [d.minutes, 1, 1440, '运行时长']] as const) {
    if (!Number.isInteger(value) || value < min || value > max) throw Error(label + '应在 ' + min + ' 到 ' + max + ' 之间。')
  }
  return {
    project, script: entry, args,
    ...(input ? { input } : {}),
    requirements: d.requirements, cpu: d.cpu, memory_gib: d.memory_gib, minutes: d.minutes,
  }
}

export function showScript(spec: Pick<TrainingSpec, 'script' | 'args'>): string {
  return [spec.script, ...(spec.args ?? [])].map(s => /^[\p{L}\p{N}._=:+/@-]+$/u.test(s) ? s : JSON.stringify(s)).join(' ')
}

export function showCommand(spec: Pick<TrainingSpec, 'script' | 'args'>): string {
  return 'python ' + showScript(spec)
}

export function draftFor(spec: TrainingSpec): TrainingDraft {
  const input = spec.input ?? ''
  const nested = input.startsWith(spec.project + '/') && input.length > spec.project.length + 1
  return {
    project: spec.project, command: showCommand(spec), requirements: !!spec.requirements,
    inputBase: nested ? 'project' : 'home', input: nested ? input.slice(spec.project.length + 1) : input,
    minutes: spec.minutes, cpu: spec.cpu, memory_gib: spec.memory_gib,
  }
}

// The terminal helper can prefill a review form. A URL cannot submit a job.
export function prefilled(hash: string, username: string): TrainingDraft {
  if (!hash.startsWith('#train=') || hash.length > 14000) throw Error('无法读取任务参数。')
  const encoded = hash.slice(7).replace(/-/g, '+').replace(/_/g, '/')
  try {
    const data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(atob(encoded), c => c.charCodeAt(0))))
    if (!data || typeof data.project !== 'string' || typeof data.script !== 'string' || !Array.isArray(data.args)
      || !data.args.every((a: unknown) => typeof a === 'string')
      || (data.input !== undefined && typeof data.input !== 'string') || typeof data.requirements !== 'boolean') throw Error()
    const d = draftFor(data)
    const checked = trainingSpec(d, username)
    if (JSON.stringify(data.args) !== JSON.stringify(checked.args) || data.script !== checked.script) throw Error()
    return draftFor(checked)
  } catch {
    throw Error('终端传来的参数不完整，请重新填写。')
  }
}
