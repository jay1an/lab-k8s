import { initialDraft, literalArgs, showCommand, showScript, trainingPaths } from './trainingInput'
import type { DataDrive, TrainingDraft, TrainingDrive } from './trainingInput'
import type { Folder } from './trainingPicker'

type Edit = Partial<TrainingDraft>
export type InputBase = TrainingDraft['inputBase']

function location(draft: TrainingDraft, user: string): string | undefined {
  try {
    return trainingPaths({ ...draft, input: '' }, user).project
  } catch {
    return undefined // A manual path can still be incomplete.
  }
}

export function inputEdit(input: string, inputBase: InputBase): Edit {
  return { input, inputBase, previousInput: undefined }
}

// Drive names in pasted absolute paths are authoritative. Never reinterpret a
// missing permission as a similarly named directory on another disk.
export function typedInput(value: string, base: InputBase, user: string): Edit {
  const clean = value.trimStart()
  for (const drive of ['datasets', 'models', 'exchange'] as const) {
    if (clean === '/' + drive || clean.startsWith('/' + drive + '/')) return inputEdit(clean, drive)
  }
  if (clean.startsWith('/我的实验文件/')) return inputEdit(clean.slice('/我的实验文件/'.length), 'exchange')
  if (clean.startsWith('/我的项目/')) return inputEdit('projects/' + clean.slice('/我的项目/'.length), 'home')
  if (['~/', '$HOME/', '/home/' + user + '/'].some(p => clean.startsWith(p))) return inputEdit(clean, 'home')
  return inputEdit(value, base)
}

function selectInput(draft: TrainingDraft, path: string, base: DataDrive, user: string): Edit {
  if ((base === 'datasets' || base === 'models') && path === '.') return inputEdit('/' + base, base)
  const project = location(draft, user)
  if (!draft.singleFile && draft.projectBase === base && project && path.startsWith(project + '/')) {
    return inputEdit(path.slice(project.length + 1), 'project')
  }
  return inputEdit(path, base)
}

function commandFor(draft: TrainingDraft, script: string, keepArgs: boolean) {
  const format = draft.launcher === 'torchrun' ? showScript : showCommand
  let args: string[] = []
  if (keepArgs && draft.command.trim()) {
    try { args = literalArgs(draft.command).slice(1) } catch { /* replace an incomplete command */ }
  }
  return format({ script, args })
}

// Never echo an invalid command (including a pasted credential) as a suggestion.
function reusableCommand(command: string) {
  if (command === initialDraft.command) return
  try {
    literalArgs(command)
    return command
  } catch {
    return undefined
  }
}

// Called both on a keystroke and on the picker return. Do not rebase an
// explicitly selected relative input onto another project without consent.
export function projectEdit(draft: TrainingDraft, project: string, projectBase: TrainingDrive,
  user: string, picked?: Folder): Edit {
  const previous = location(draft, user)
  const single = picked ? !!picked.single : project.trim().endsWith('.py')
  const same = previous && draft.projectBase === projectBase && previous === location({ ...draft, project, projectBase }, user)
  const switched = !!draft.project.trim() && (!same || !!draft.singleFile !== single)
  const edit: Edit = { project, projectBase, singleFile: single }
  if ((switched || single) && draft.inputBase === 'project') {
    const relative = draft.input.trim()
    edit.inputBase = draft.projectBase
    edit.input = previous && relative ? previous + '/' + relative.replace(/^(\.\/)+/, '') : ''
    edit.previousInput = relative || undefined
  }
  if (switched && (picked || draft.entryBound)) {
    edit.command = ''
    edit.entryBound = false
    edit.requirements = false
    if (draft.command) edit.previousCommand = reusableCommand(draft.command)
  }
  if (single) edit.requirements = false
  if (picked || single) {
    const script = picked?.script ?? project.trim().split('/').at(-1)!
    if (script) {
      edit.command = commandFor(draft, script, !switched)
      edit.entryBound = true
      if (edit.command === edit.previousCommand) edit.previousCommand = undefined
    } else if (switched || !draft.project.trim() || draft.command === initialDraft.command) {
      if (!switched) edit.previousCommand = reusableCommand(draft.command)
      edit.command = ''
    }
    if (picked && !picked.requirements) edit.requirements = false
  }
  return edit
}

export function typedProject(draft: TrainingDraft, value: string, user: string): Edit {
  if (/^\/(?:exchange|我的实验文件)\//.test(value)) {
    return projectEdit(draft, value.replace(/^\/(?:exchange|我的实验文件)\//, ''), 'exchange', user)
  }
  if (value.startsWith('/我的项目/')) return projectEdit(draft, value.replace(/^\/我的项目\//, 'projects/'), 'home', user)
  const home = ['~/', '$HOME/', '/home/' + user + '/'].some(p => value.startsWith(p))
  return projectEdit(draft, value, home ? 'home' : draft.projectBase, user)
}

export function folderChanges(draft: TrainingDraft, folder: Folder, user: string): Edit {
  const base = folder.source === 'projects' ? 'home' : (folder.source ?? 'exchange')
  const path = base === 'home' ? 'projects/' + folder.path : folder.path
  if (folder.purpose === 'input') return selectInput(draft, path, base, user)
  if (base !== 'home' && base !== 'exchange') throw Error('请从个人盘或实验文件中选择代码。')
  return projectEdit(draft, path, base, user, folder)
}
