import type { HardwareRequest, TrainingResume, TrainingSpec } from '../api/training'
import { preferences } from './trainingHardware'

export type TrainingDrive = 'home' | 'exchange'
export type DataDrive = TrainingDrive | 'datasets' | 'models'

export interface TrainingDraft extends HardwareRequest {
  example?: number
  checkpoint?: Pick<TrainingResume, 'argument' | 'path'>
  project: string
  projectBase: TrainingDrive
  command: string
  input: string
  inputBase: DataDrive | 'project'
  singleFile?: boolean
  // Local edits only. A bound input stays on its original disk until the
  // student decides what to do after switching projects.
  previousInput?: string
  previousCommand?: string
  entryBound?: boolean
  requirements: boolean
  minutes: number
  cpu: number
  memory_gib: number
}

export const initialDraft: TrainingDraft = {
  project: '', projectBase: 'home', command: 'python train.py', input: '', inputBase: 'home', requirements: false,
  minutes: 60, cpu: 1, memory_gib: 2,
}

const bytes = (s: string) => new TextEncoder().encode(s).length
const sensitive = /(?:^|[-_.])(?:password|passwd|token|secret|api[-_]?key|access[-_]?key|private[-_]?key)(?:$|[=:])/i
const controls = /\p{Cc}/u

// The command copied from a DDP result can be pasted back into the form.
// Convert only the supported local launcher to visible fields. Other torchrun
// options (node lists, rendezvous, etc.) are never forwarded to the launcher.
export function distributedCommand(command: string): {
  command: string; launcher: 'torchrun'; gpu_count: number; node_count?: 2
} | undefined {
  const group = /^ *torchrun +--nnodes=2 +--nproc-per-node=([1-4]) +(.+)$/u.exec(command)
  if (group) {
    const parsed = distributedCommand('torchrun --nproc-per-node=' + 2 * Number(group[1]) + ' ' + group[2])
    if (parsed) return { ...parsed, node_count: 2 as const }
    return
  }
  const match = /^ *torchrun +--(?:nproc-per-node|nproc_per_node)(?:=| +)([2-8]) +(.+)$/u.exec(command)
  if (!match || controls.test(command)) return
  try {
    const [entry] = literalArgs(match[2])
    if (match[2].trimStart().startsWith('-') || /^(?:python|python3) +/.test(match[2].trimStart())) return
    relative(entry, '脚本')
  } catch { return }
  return { command: match[2], gpu_count: Number(match[1]), launcher: 'torchrun' as const }
}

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

export function exchangePath(path: string) {
  try {
    return relative(path, '实验文件') === path
  } catch {
    return false
  }
}

export function displayProject(spec: TrainingSpec) {
  if (spec.project_source === 'example') return spec.node_count === 2 ? '双机示例 · 线性回归' : spec.gpu_count === 2 ? '双卡示例 · 线性回归' : '单卡示例 · 线性回归'
  return spec.project_source === 'exchange' ? '/exchange/' + spec.project : spec.project
}

export function drivePath(drive: DataDrive, path: string) {
  if ((drive === 'datasets' || drive === 'models') && path === '.') return '/' + drive
  return (drive === 'home' ? '~/' : '/' + drive + '/') + path
}

function onDrive(value: string, drive: DataDrive, label: string, user: string) {
  if (drive === 'home') return relative(value, label, user)
  if (drive === 'datasets' || drive === 'models') {
    const prefix = '/' + drive + '/'
    const raw = value.trim()
    if (raw === '/' + drive || raw === prefix) return '.'
    const path = (raw.startsWith(prefix) ? raw.slice(prefix.length) : raw).replace(/\/+$/, '')
    if (!exchangePath(path)) throw Error('请填写 ' + prefix + ' 下的子目录。')
    return path
  }
  if (drive !== 'exchange') throw Error('请选择目录所在的盘。')
  const path = value.trim().replace(/^\/exchange\//, '').replace(/\/+$/, '')
  if (!exchangePath(path)) throw Error(label + '应是“我的实验文件”内的子目录。')
  return path
}

// Identical paths on different drives refer to unrelated files. Only an
// input inside the same project can also be addressed by a relative path.
export function trainingPaths(d: TrainingDraft, user: string) {
  if (d.projectBase !== 'home' && d.projectBase !== 'exchange') throw Error('请选择个人盘或我的实验文件中的代码。')
  const project = onDrive(d.project, d.projectBase, '项目目录', user)
  const drive = d.inputBase === 'project' ? d.projectBase : d.inputBase
  if (!d.input.trim()) return { project, input: '', nested: '', drive }
  let value = d.input.trim()
  if (d.inputBase === 'project') {
    if (d.singleFile) throw Error('单脚本没有项目子目录，请单独选择数据来源。')
    value = value.replace(/^(\.\/)+/, '')
    if (!value || /^(?:\/|~|\$HOME(?:\/|$))/.test(value)) {
      throw Error('请填写项目下的文件夹，例如 data/train。')
    }
    value = project + '/' + value
  }
  // A fully qualified path wins over a stale dropdown, even when pasted.
  const absolute = value.match(/^\/(datasets|models|exchange)(?:\/|$)/)?.[1] as DataDrive | undefined
  const source = absolute ?? drive
  const input = onDrive(value, source, '数据目录', user)
  const nested = source === d.projectBase && input.startsWith(project + '/') ? input.slice(project.length + 1) : ''
  return { project, input, nested, drive: source }
}

// Previewing an example must never erase a half-filled personal project.
// Only this fixed recipe crosses the wire; no paths or arguments are inherited.
export function exampleDraft(count: number): TrainingDraft {
  return { ...initialDraft, example: count, gpu_count: count, ...(count > 2 ? { node_count: 2 as const, cpu: 2, memory_gib: 4 } : {}), launcher: count > 1 ? 'torchrun' : 'python',
    project: 'linear', command: count > 1 ? 'train_ddp.py' : 'python train.py', minutes: 5 }
}

export function trainingSpec(d: TrainingDraft, user: string): TrainingSpec {
  if (d.example) {
    const recipe = exampleDraft(d.example)
    return { project_source: 'example', project: recipe.project, script: d.example > 1 ? 'train_ddp.py' : 'train.py',
      args: [], ...(recipe.node_count ? { node_count: recipe.node_count } : {}), cpu: recipe.cpu, memory_gib: recipe.memory_gib, minutes: recipe.minutes, gpu_count: d.example,
      launcher: recipe.launcher, gpu_tier: 'standard', environment: d.environment }
  }
  if (d.node_count === 2 && (d.cpu % 2 || d.memory_gib < 4 || d.memory_gib % 2)) {
    throw Error('双机平均分配资源，请选择偶数核 CPU 和至少 4 GiB 的偶数内存。')
  }
  if (d.previousInput) throw Error('项目已更换，请确认只读数据目录。')
  const { project, input, nested, drive } = trainingPaths(d, user)
  const [script, ...args] = literalArgs(d.command)
  const entry = relative(script, '脚本')
  if (d.singleFile && (d.requirements || entry !== project.split('/').at(-1) ||
      (drive === d.projectBase && (input === project || nested)))) {
    throw Error('单脚本模式只运行选中的 .py 文件。需要其他文件时请选择整个项目目录。')
  }
  if (nested && (entry === nested || entry.startsWith(nested + '/'))) {
    throw Error('运行脚本在只读数据目录内。请把脚本放在数据目录外，或重新选择数据目录。')
  }
  for (const [value, min, max, label] of [[d.cpu, 1, 8, 'CPU 核数'], [d.memory_gib, 2, 32, '内存'], [d.minutes, 1, 1440, '运行时长']] as const) {
    if (!Number.isInteger(value) || value < min || value > max) throw Error(label + '应在 ' + min + ' 到 ' + max + ' 之间。')
  }
  return {
    ...preferences(d), project, script: entry, args,
    ...(d.singleFile ? { single_file: true } : {}),
    ...(d.projectBase === 'exchange' ? { project_source: 'exchange' } : {}),
    ...(input ? { input } : {}),
    ...(input && drive !== 'home' ? { input_source: drive } : {}),
    requirements: d.requirements, cpu: d.cpu, memory_gib: d.memory_gib, minutes: d.minutes,
  }
}

export function showScript(spec: Pick<TrainingSpec, 'script' | 'args'>): string {
  return [spec.script, ...(spec.args ?? [])].map(s => /^[\p{L}\p{N}._=:+/@-]+$/u.test(s) ? s : JSON.stringify(s)).join(' ')
}

export function showCommand(spec: Pick<TrainingSpec, 'script' | 'args' | 'launcher' | 'gpu_count' | 'node_count'>): string {
  const prefix = spec.launcher === 'torchrun' ? (spec.node_count === 2 ?
    'torchrun --nnodes=2 --nproc-per-node=' + (spec.gpu_count ?? 0) / 2 + ' ' :
    'torchrun --nproc-per-node=' + spec.gpu_count + ' ') : 'python '
  return prefix + showScript(spec)
}

export function draftFor(spec: TrainingSpec): TrainingDraft {
  if (spec.project_source === 'example') return spec.node_count === 2 ? exampleDraft(spec.gpu_count ?? 1) : { ...initialDraft, example: spec.gpu_count === 2 ? 2 : 1 }
  const input = spec.input === '.' && (spec.input_source === 'datasets' || spec.input_source === 'models')
    ? drivePath(spec.input_source, '.') : spec.input ?? ''
  const nested = spec.project_source === spec.input_source && input.startsWith(spec.project + '/') && input.length > spec.project.length + 1
  return {
    example: undefined, ...preferences(spec),
    project: spec.project, projectBase: spec.project_source ?? 'home',
    ...(spec.single_file ? { singleFile: true } : {}),
    command: spec.launcher === 'torchrun' ? showScript(spec) : showCommand(spec), requirements: !!spec.requirements,
    inputBase: nested ? 'project' : spec.input_source ?? 'home', input: nested ? input.slice(spec.project.length + 1) : input,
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
      || (data.project_source !== undefined && data.project_source !== 'exchange')
      || (data.input_source !== undefined && (!['exchange', 'datasets', 'models'].includes(data.input_source) || !data.input?.trim()))
      || (data.single_file !== undefined && typeof data.single_file !== 'boolean')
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
