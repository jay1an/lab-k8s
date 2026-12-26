import { workspaceGpuLabel } from '../lib/workspaceHardware'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowUpCircle, LoaderCircle, Play, Square } from 'lucide-react'
import { Link } from 'react-router-dom'
import { actionError, changeWorkspace, savedPlan, specProblem } from '../api/coderWorkspaces'
import type { Snapshot, StartPlan } from '../api/coderWorkspaces'
import { usePortal } from '../portal/PortalProvider'
import { Modal } from './ui'

export function WorkspaceAction({ row, changed, coderHref, explicitStop = false }: {
  row: Snapshot
  changed: (id: string) => void
  coderHref: string | null
  explicitStop?: boolean
}) {
  const { api, me, noteStop } = usePortal()
  const owner = me?.subject.coder_user_id ?? ''
  const [confirm, setConfirm] = useState(false)
  const [plan, setPlan] = useState<StartPlan | null>(null)
  const [problem, setProblem] = useState('')
  const [pending, setPending] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const stopping = row.status === 'running'
  const update = !stopping && row.outdated && !row.personal
  const label = stopping ? '停止' : update ? '更新并启动' : '启动'
  const close = useCallback(() => {
    if (pending) return
    abort.current?.abort()
    abort.current = null
    setConfirm(false)
    setPlan(null)
    setProblem('')
  }, [pending])

  useEffect(() => () => abort.current?.abort(), [])
  if (!row.canChange || !me || owner !== row.owner || me.subject.status !== 'active' ||
      (!stopping && (row.status !== 'stopped' || me.home.status !== 'READY' || (row.personal && row.needsUpdate)))) return null

  const run = async () => {
    if (abort.current || pending) return
    setProblem('')
    setConfirm(true)
    setPending(true)
    const ctrl = new AbortController()
    abort.current = ctrl
    try {
      const move = await changeWorkspace(api, owner, row, stopping ? 'stop' : update ? 'update' : 'start', ctrl.signal)
      if (!ctrl.signal.aborted) {
        setConfirm(false)
        if (move.transition === 'stop') noteStop(move.id)
        changed(move.id)
      }
    } catch (e) {
      if (!ctrl.signal.aborted) setProblem(actionError(e))
    } finally {
      if (!ctrl.signal.aborted) {
        abort.current = null
        setPending(false)
      }
    }
  }

  const review = async () => {
    if (pending || abort.current) return
    if (!stopping && !update) return run()
    setConfirm(true)
    if (stopping) return
    const ctrl = new AbortController()
    abort.current = ctrl
    try {
      const stored = await savedPlan(api, owner, row, ctrl.signal)
      if (ctrl.signal.aborted) return
      setPlan(stored)
      const problem = specProblem(stored.cpu, stored.memory, me)
      if (stored.personalId) setProblem('个人镜像请在 Coder 中检查版本。')
      else if (problem) setProblem(problem)
    } catch (e) {
      if (!ctrl.signal.aborted) setProblem(actionError(e))
    } finally {
      if (!ctrl.signal.aborted) abort.current = null
    }
  }

  return <>
    <button className={'btn btn-small ' + (stopping ? 'btn-ghost' : 'btn-secondary')} type="button"
      onClick={() => void review()} disabled={pending}>
      {stopping ? <Square /> : update ? <ArrowUpCircle /> : <Play />}{label}{stopping && explicitStop && '工作区'}
    </button>
    {confirm ? <Modal title={label + '工作区'} onClose={close} footer={<>
      <button className="btn btn-secondary" type="button" disabled={pending} onClick={close}>{problem ? '关闭' : '取消'}</button>
      {problem ? coderHref && <a className="btn btn-primary" href={coderHref} target="_blank" rel="noopener noreferrer">在 Coder 中查看</a> :
        <button className={'btn ' + (stopping ? 'btn-danger' : 'btn-primary')} type="button"
          disabled={pending || (!plan && update)} onClick={() => void run()}>
          {pending ? <><LoaderCircle className="spinning" />正在提交</> : stopping ? '确认停止' : label}
        </button>}
    </>}>
      <div className="ws-review">
        <strong>{row.name}</strong>
        {stopping ? <p>请先保存进度。停止会中断终端和工作区内的程序，个人盘文件会保留。单独提交的 GPU 任务会继续运行。</p> :
          update ? <>
            {plan ? <p>{plan.cpu} 核 · {plan.memory} GiB{plan.count ? ' · ' + workspaceGpuLabel(row.slug) + ' × ' + plan.count : ''}</p> :
              !problem ? <p role="status">正在核对原有配置…</p> : null}
            {!problem ? <p>用最新模板启动，沿用原来的资源配置和个人盘。基础环境可能变化。</p> : null}
            {!problem && coderHref ? <a href={coderHref} target="_blank" rel="noopener noreferrer">在 Coder 中查看版本</a> : null}
          </> : null}
        {problem ? <p className="danger-text" role="alert">{problem}</p> : null}
        {problem.includes('GPU 额度') ? <Link to="/requests/new?pool=gpu-standard">申请 GPU 额度</Link> : null}
      </div>
    </Modal> : null}
  </>
}
