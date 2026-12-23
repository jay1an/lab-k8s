import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Play } from 'lucide-react'
import { actionError, changeWorkspace, cpuNotebook, savedPlan, specProblem } from '../api/coderWorkspaces'
import type { Move, Snapshot } from '../api/coderWorkspaces'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { Modal } from './ui'

type Props = {
  choices: Snapshot[]
  onStarted: (move: Move) => void
  onClose: () => void
}

// Selection is pinned to one specific stopped build. A background refresh must
// never silently switch the button to a different workspace.
export function ResumeNotebook({ choices, onStarted, onClose }: Props) {
  const { api, me } = usePortal()
  const [selected, select] = useState(choices[0]?.build ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef<AbortController | null>(null)
  const row = choices.find(w => w.build === selected)
  const owner = me?.subject.coder_user_id
  const plan = useAsync(async () => {
    if (!owner || !row || !api.listWorkspaceImages) return null
    const [spec, images] = await Promise.all([savedPlan(api, owner, row), api.listWorkspaceImages()])
    return { spec, images: images.items, build: row.build, owner }
  }, [api, owner, row?.build], selected)
  useEffect(() => () => lock.current?.abort(), [])
  const checked = row && plan.data?.build === selected && plan.data.owner === owner && !plan.error ? plan.data : null
  const match = row && checked ? cpuNotebook(row, checked.spec, checked.images) : null
  const problem = !row ? '工作区状态已变化，请重新选择。' :
    plan.error ? actionError(plan.error) : plan.loading ? '' :
    !match || !checked || !me ? '此工作区没有可用的 JupyterLab。' :
    specProblem(checked.spec.cpu, checked.spec.memory, me)
  const start = async () => {
    if (lock.current || !match || !checked || !row || problem || plan.loading || error) return
    const ctrl = new AbortController()
    lock.current = ctrl
    setBusy(true)
    try {
      const move = await changeWorkspace(api, checked.owner, row, match.update ? 'update' : 'start', ctrl.signal, checked.spec)
      if (!ctrl.signal.aborted) onStarted(move)
    } catch (cause) {
      if (!ctrl.signal.aborted) setError(actionError(cause))
    } finally {
      lock.current = null
      if (!ctrl.signal.aborted) setBusy(false)
    }
  }
  return <Modal title="用 CPU 工作区查看结果" onClose={() => { if (!lock.current) onClose() }} footer={<>
    <button type="button" className="btn btn-ghost" disabled={busy} onClick={onClose}>取消</button>
    {error || problem ? <Link to="/workspaces" className="btn btn-secondary">我的工作区</Link> :
      <button type="button" className="btn btn-primary" onClick={() => void start()} disabled={busy || !match || plan.loading}>
        <Play />{busy ? '正在提交…' : match?.update ? '更新并启动' : '启动工作区'}
      </button>}
  </>}>
    <div className="task-viewer">
      {choices.length > 1 || !row ? <label>工作区
        <select aria-label="CPU 工作区" disabled={busy} value={selected}
          onChange={e => { setError(''); select(e.target.value) }}>
          {!row && <option value={selected} disabled>重新选择工作区</option>}
          {choices.map(item => <option key={item.build} value={item.build}>{item.name}</option>)}
        </select>
      </label> : <strong>{row?.name}</strong>}
      {match && checked && <p>{match.image.label} · {checked.spec.cpu} 核 · {checked.spec.memory} GiB</p>}
      {error || problem ? <p className="danger-text" role="alert">{error || problem}</p> :
        plan.loading ? <p role="status">正在检查工作区…</p> : <>
          {match?.update && <p>将使用最新模板，保留原有配置和个人盘。</p>}
          <p>就绪后可在本页打开结果目录。</p>
        </>}
    </div>
  </Modal>
}
