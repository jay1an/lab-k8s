import { FolderOpen } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { cloudFolderPickerEnabled, type CloudFolderSource } from '../lib/cloudDrive'
import { pickFolder, type Folder, type PickPurpose } from '../lib/trainingPicker'
import { drivePath, trainingPaths, type TrainingDraft } from '../lib/trainingInput'
import { folderChanges, inputEdit, projectEdit, typedInput, typedProject, type InputBase } from '../lib/trainingSelection'
import { Field } from './ui'

interface Props {
  draft: TrainingDraft
  update: (change: Partial<TrainingDraft>) => void
  pending: boolean
  exchange: boolean
  cloudExchange?: boolean
  projects?: boolean
  datasets?: boolean
  models?: boolean
  owner: string
  user: string
}

const locations = {
  home: '个人盘', project: '项目内', exchange: '我的实验文件', datasets: '公共数据集', models: '公共模型',
}

function InputLocation({ draft, user }: Pick<Props, 'draft' | 'user'>) {
  if (draft.input.trim() && draft.project.trim()) {
    try {
      const { input, nested, drive } = trainingPaths(draft, user)
      return <><bdi>{drivePath(drive, input)}</bdi>{nested ? ' · 可用相对路径或 /input 读取。' : ' · 通过 /input 读取。'}</>
    } catch (error) {
      if (error instanceof Error) return <span className="field-error">{error.message}</span>
    }
  }
  return draft.inputBase === 'project' ? '可用相对路径或 /input 读取。' : '训练时通过 /input 读取。'
}

interface Hint extends Pick<Folder, 'requirements' | 'data' | 'script'> {
  project: string
  base: TrainingDraft['projectBase']
}

export function TrainingFiles({ draft, update, pending, exchange, cloudExchange = true,
  projects = true, datasets = false, models = false, owner, user }: Props) {
  const close = useRef<() => void>(undefined)
  const [problem, setProblem] = useState('')
  const [hint, setHint] = useState<Hint>()
  const canPickExchange = exchange && cloudExchange
  const picker = (canPickExchange || projects) && cloudFolderPickerEnabled()
  const found = hint && draft.projectBase === hint.base && hint.project === draft.project ? hint : undefined
  const access = { projects, exchange: canPickExchange, datasets, models }
  // A delayed tab must not replace a later edit, or undo an access change.
  useLayoutEffect(() => () => {
    close.current?.()
    close.current = undefined
  }, [owner, picker, projects, canPickExchange, datasets, models, pending, draft.projectBase, draft.project,
    draft.command, draft.inputBase, draft.input, draft.requirements, draft.launcher, draft.previousInput])

  function edit(change: Partial<TrainingDraft>) {
    setProblem('')
    if ('project' in change) setHint(undefined)
    update(change)
  }

  function select(purpose: PickPurpose) {
    close.current?.()
    setProblem('')
    try {
      const base = purpose === 'input' && draft.inputBase !== 'project' ? draft.inputBase : draft.projectBase
      const drive: CloudFolderSource = base === 'home' ? 'projects' : base
      const start = access[drive] ? drive : projects ? 'projects' : 'exchange'
      close.current = pickFolder(purpose, owner, start, access, folder => {
        if (!access[folder.source ?? 'exchange']) throw Error('目录权限已变更，请重新选择。')
        const change = folderChanges(draft, folder, user)
        update(change)
        if (change.project && change.projectBase) {
          setHint({ project: change.project, base: change.projectBase, script: folder.script,
            requirements: folder.requirements, data: folder.data })
        }
      }, setProblem)
    } catch {
      setProblem('网盘窗口无法打开，请检查弹窗设置或直接填写目录。')
    }
  }

  function field(key: PickPurpose) {
    const project = key === 'project'
    const label = project ? '项目目录' : '只读数据目录'
    const id = 'task-' + key
    const base = project ? draft.projectBase : draft.inputBase
    const path = draft[key]
    const options: InputBase[] = ['home']
    if (!project && !draft.singleFile) options.push('project')
    if (exchange || base === 'exchange') options.push('exchange')
    if (!project && (datasets || base === 'datasets')) options.push('datasets')
    if (!project && (models || base === 'models')) options.push('models')
    const placeholder = project ? 'projects/demo 或 projects/train.py' : base === 'project' ? 'data/train'
      : base === 'datasets' || base === 'models' ? '/' + base + '/…' : 'data/flowers'
    return <div className="field">
      <div className="task-path-heading">
        <label className="field-label" htmlFor={id}>{project && draft.singleFile ? '单个脚本' : label}{!project && '（可选）'}</label>
        {picker && <button type="button" className="btn btn-small btn-ghost" disabled={pending}
          aria-label={'从网盘选择' + label} onClick={() => select(key)}><FolderOpen />从网盘选</button>}
      </div>
      <div className="task-input-path">
        {options.length > 1 && <select aria-label={project ? '项目目录位置' : '数据目录位置'}
          value={base} disabled={pending} onChange={e => {
            const value = e.target.value as InputBase
            if (project) edit(projectEdit(draft, path, value === 'exchange' ? 'exchange' : 'home', user))
            else {
              const keep = !/^(?:\/|~|\$HOME)/.test(path.trim()) && !draft.previousInput
              const next = keep && path.trim() ? path : (value === 'datasets' || value === 'models') ? '/' + value : ''
              edit(inputEdit(next, value))
            }
          }}>
          {options.map(value => <option key={value} value={value}>{locations[value]}</option>)}
        </select>}
        <input id={id} aria-label={project && draft.singleFile ? '单个脚本' : label}
          aria-describedby={id + '-location'} autoComplete="off" spellCheck={false}
          value={path} placeholder={placeholder}
          onChange={e => edit(project ? typedProject(draft, e.target.value, user) : typedInput(e.target.value, base, user))}
          required={project} disabled={pending} />
      </div>
      <div id={id + '-location'} className="field-hint">
        {!project ? <InputLocation draft={draft} user={user} /> : draft.singleFile ? '仅复制此脚本。'
          : found && !found.script && !draft.command ? '请选择或填写入口脚本。' : '代码副本限 512 MiB，大文件可选为只读数据。'}
      </div>
    </div>
  }

  return <>
    {field('project')}
    <Field label="运行命令" hint={draft.launcher === 'torchrun'
      ? '系统会用 torchrun 启动这个脚本。' : '在项目副本中运行，原文件保留。'}>
      <input className="task-code" aria-label="运行命令" value={draft.command}
        onChange={e => edit({ command: e.target.value, previousCommand: undefined, entryBound: !!draft.project.trim() })}
        placeholder="python train.py --epochs 20" spellCheck={false} autoComplete="off" required disabled={pending} />
    </Field>
    {draft.previousCommand && !draft.singleFile && <div className="task-file-actions">
      <button type="button" disabled={pending} className="btn btn-small btn-ghost"
        onClick={() => edit({ command: draft.previousCommand!, previousCommand: undefined, entryBound: true })}>
        沿用原命令
      </button>
      <code>{draft.previousCommand}</code>
    </div>}
    {!draft.singleFile && <label className="task-check">
      <input type="checkbox" checked={draft.requirements} disabled={pending}
        onChange={e => edit({ requirements: e.target.checked, entryBound: !!draft.project.trim() })} />
      <span>安装项目里的 requirements.txt{found?.requirements && <small>已找到</small>}</span>
    </label>}
    {field('input')}
    {draft.previousInput ? <div className="task-data-review" role="status">
      <strong>项目已更换，确认数据来源</strong>
      <div className="task-file-actions">
        {draft.input && <button type="button" className="btn btn-secondary btn-small" disabled={pending}
          onClick={() => edit({ previousInput: undefined })}>保留原目录</button>}
        {!draft.singleFile && <button type="button" className="btn btn-secondary btn-small" disabled={pending}
          onClick={() => edit(inputEdit(draft.previousInput!, 'project'))}>改用新项目下的 {draft.previousInput}</button>}
        <button type="button" className="btn btn-ghost btn-small" disabled={pending}
          onClick={() => edit(inputEdit('', 'home'))}>移除数据目录</button>
      </div>
    </div> : found?.data && !draft.input && <div className="task-file-actions">
      <button type="button" className="btn btn-small btn-secondary" disabled={pending}
        onClick={() => edit(inputEdit('data', 'project'))}>使用项目中的 data 目录</button>
    </div>}
    {problem && <div role="alert" className="field-error">{problem}</div>}
  </>
}
