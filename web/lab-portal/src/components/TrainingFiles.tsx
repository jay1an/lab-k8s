import { FolderOpen } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { cloudFolderPickerEnabled } from '../lib/cloudDrive'
import { folderChanges, pickFolder } from '../lib/trainingPicker'
import type { PickPurpose } from '../lib/trainingPicker'
import { trainingPaths } from '../lib/trainingInput'
import type { TrainingDraft } from '../lib/trainingInput'
import { Field } from './ui'

interface Props {
  draft: TrainingDraft
  update: (change: Partial<TrainingDraft>) => void
  pending: boolean
  exchange: boolean
  cloudExchange?: boolean
  projects?: boolean
  owner: string
  user: string
}

function InputLocation({ draft, user }: Pick<Props, 'draft' | 'user'>) {
  if (draft.input.trim() && draft.project.trim()) {
    try {
      const { input, nested, drive } = trainingPaths(draft, user)
      return <><bdi>{drive === 'exchange' ? '/exchange/' : '~/'}{input}</bdi>{nested ? ' · 可用相对路径或 /input，不复制数据。' : ' · 通过 /input 读取。'}</>
    } catch (error) {
      if (error instanceof Error) return <span className="field-error">{error.message}</span>
    }
  }
  return draft.inputBase === 'project' ? '可用相对路径或 /input 读取。' : '训练时通过 /input 读取。'
}

function editedPath(key: PickPurpose, value: string, exchange: boolean, projects: boolean): Partial<TrainingDraft> {
  const prefix = /^\/(?:exchange|我的实验文件)\//
  const base = key === 'project' ? 'projectBase' : 'inputBase'
  if (exchange && prefix.test(value)) return { [key]: value.replace(prefix, ''), [base]: 'exchange' }
  if (projects && value.startsWith('/我的项目/')) return { [key]: 'projects/' + value.slice('/我的项目/'.length), [base]: 'home' }
  if (/^(?:~\/|\$HOME\/|\/home\/)/.test(value)) return { [key]: value, [base]: 'home' }
  return { [key]: value }
}

export function TrainingFiles({ draft, update, pending, exchange, cloudExchange=true, projects=true, owner, user }: Props) {
  const close = useRef<() => void>()
  const [problem, setProblem] = useState('')
  const [hint, setHint] = useState({ path: '', base: '', requirements: false, script: '' })
  const canPickExchange = exchange && cloudExchange
  const picker = (canPickExchange || projects) && cloudFolderPickerEnabled()
  const found = draft.projectBase === hint.base && draft.project && hint.path === draft.project
  // Only accept the response while the initiating fields are still current.
  useLayoutEffect(() => () => {
    close.current?.()
    close.current = undefined
  }, [owner, picker, projects, canPickExchange, pending, draft.projectBase, draft.project, draft.command, draft.inputBase, draft.input])

  function select(purpose: PickPurpose) {
    close.current?.()
    setProblem('')
    try {
      const base = purpose === 'input' && draft.input && draft.inputBase !== 'project'
        ? draft.inputBase : draft.projectBase
      close.current = pickFolder(purpose, owner, projects && (base === 'home' || !canPickExchange) ? 'projects' : 'exchange', folder => {
        try {
          if (folder.source === 'projects' ? !projects : !canPickExchange) {
            setProblem('目录权限已变更，请重新选择。')
            return
          }
          const change = folderChanges(draft, folder, user)
          update(change)
          if (change.project && change.projectBase) {
            setHint({ path: change.project, base: change.projectBase, script: folder.script, requirements: folder.requirements })
          }
        } catch (error) {
          setProblem(error instanceof Error ? error.message : '无法填入项目。')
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
    return <div className="field">
      <div className="task-path-heading">
        <label className="field-label" htmlFor={id}>{label}{!project && '（可选）'}</label>
        {picker && <button type="button" className="btn btn-small btn-ghost" disabled={pending}
          aria-label={'从网盘选择' + label} onClick={() => select(key)}><FolderOpen />从网盘选</button>}
      </div>
      <div className="task-input-path">
        {(!project || exchange || base === 'exchange') && <select aria-label={project ? '项目目录位置' : '数据目录位置'}
          value={base} disabled={pending} onChange={e => {
            const value = e.target.value
            setProblem('')
            if (project) update({ projectBase: value === 'exchange' ? 'exchange' : 'home' })
            else update({ inputBase: value === 'project' || value === 'exchange' ? value : 'home' })
          }}>
          <option value="home">个人盘</option>
          {!project && <option value="project">项目内</option>}
          {(exchange || base === 'exchange') && <option value="exchange">我的实验文件</option>}
        </select>}
        <input id={id} aria-label={label} aria-describedby={id + '-location'} autoComplete="off" spellCheck={false}
          value={path} placeholder={project ? '例如 projects/resnet' : base === 'project' ? '例如 data' : '例如 data/flowers'}
          onChange={e => { setProblem(''); update(editedPath(key, e.target.value, exchange, projects)) }}
          required={project} disabled={pending} />
      </div>
      <div id={id + '-location'} className="field-hint">
        {project ? (found && !hint.script ? '请选择或填写入口脚本。' : '代码副本限 512 MiB，大文件可选为只读数据。')
          : <InputLocation draft={draft} user={user} />}
      </div>
    </div>
  }

  return <>
    {field('project')}
    <Field label="运行命令" hint={draft.launcher === 'torchrun'
      ? '系统会用 torchrun 启动这个脚本。' : '在项目副本中运行，原文件保留。'}>
      <input className="task-code" aria-label="运行命令" value={draft.command}
        onChange={e => { setProblem(''); update({ command: e.target.value }) }}
        placeholder="python train.py --epochs 20" spellCheck={false} autoComplete="off" required disabled={pending} />
    </Field>
    <label className="task-check"><input type="checkbox" checked={draft.requirements} disabled={pending}
      onChange={e => update({ requirements: e.target.checked })} />
      <span>安装项目里的 requirements.txt{found && hint.requirements && <small>已找到</small>}</span>
    </label>
    {field('input')}
    {problem && <div role="alert" className="field-error">{problem}</div>}
  </>
}
