import { isGpuTemplate } from '../lib/workspaceHardware'
import { useEffect, useRef, useState } from 'react'
import { Pencil, X } from 'lucide-react'
import { actionError, autoStopOptions, extendGpuRun, extensionDeadline, saveGpuSchedule, type Snapshot } from '../api/coderWorkspaces'
import { formatDateTime } from '../lib/format'
import { refreshPortalData } from '../lib/refresh'
import { usePortal } from '../portal/PortalProvider'
import { Field, Modal } from './ui'

function scheduleLabel(hours: number) {
  if (hours === 0) return '手动停止'
  return '启动 ' + (Number.isInteger(hours) ? hours + ' 小时' : Math.round(hours * 60) + ' 分钟') + '后'
}

export function AutoStopField({ hours, setHours, disabled }: {
  hours: number; setHours: (hours: number) => void; disabled: boolean
}) {
  const choices = [0, ...autoStopOptions]
  return <Field label="自动停止" hint={hours ? '使用中可能顺延。仅运行后台脚本时，到点会中断。' : undefined}>
    <select aria-label="自动停止" value={hours} disabled={disabled} onChange={e => setHours(Number(e.target.value))}>
      {!choices.includes(hours) && <option value={hours} disabled>{scheduleLabel(hours)}</option>}
      {choices.map(h => <option key={h} value={h}>{scheduleLabel(h)}</option>)}
    </select>
  </Field>
}

// Acknowledgement only hides this build in this tab. The normal stop action
// remains the only way to release a running workspace from this screen.
function GPUWaitNotice({ row }: { row: Snapshot }) {
  const key = 'lab.gpuNotice.' + row.id
  const [dismissed, setDismissed] = useState(() => {
    try {
      return sessionStorage.getItem(key) === row.build
    } catch {
      return false
    }
  })
  if (dismissed) return null
  function dismiss() {
    setDismissed(true)
    try {
      sessionStorage.setItem(key, row.build)
    } catch {
      // Private browsing may disable session storage.
    }
  }
  return (
    <div className="ws-wait">
      <span>有训练在等显卡。近 20 分钟用量很低，调试结束后可停止工作区。</span>
      <button type="button" className="shell-icon" onClick={dismiss} aria-label="关闭显卡排队提醒">
        <X aria-hidden="true" />
      </button>
    </div>
  )
}

// A real deadline takes precedence over a courtesy hint. Neither changes
// the schedule without an explicit user action.
export function WorkspaceNotice({ row, suggestRelease }: { row: Snapshot; suggestRelease?: boolean }) {
  const { api, me } = usePortal()
  const [now, setNow] = useState(Date.now)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef<AbortController | null>(null)
  const remaining = Date.parse(row.autoStopAt ?? '') - now
  useEffect(() => {
    if (!(remaining > 0)) return
    const timer = setTimeout(() => setNow(Date.now()), Math.min(60_000,remaining))
    return () => clearTimeout(timer)
  }, [remaining])
  useEffect(() => () => lock.current?.abort(), [])
  if (me?.subject.status !== 'active' || row.owner !== me.subject.coder_user_id ||
      !isGpuTemplate(row.slug) || row.status !== 'running') return null
  if (!row.autoStopAt || remaining > 1_800_000) {
    return suggestRelease && row.canChange ? <GPUWaitNotice key={row.build} row={row} /> : null
  }
  if (!(remaining > 0)) return null

  const next = extensionDeadline(row, now)
  const extend = async () => {
    if (!next || lock.current || error) return
    const ctrl = new AbortController()
    lock.current = ctrl
    setPending(true)
    try {
      await extendGpuRun(api, row.owner, row, ctrl.signal)
      if (!ctrl.signal.aborted) refreshPortalData()
    } catch (e) {
      if (!ctrl.signal.aborted) setError(actionError(e))
    } finally {
      lock.current = null
      if (!ctrl.signal.aborted) setPending(false)
    }
  }
  return <div className="ws-countdown">
    <span role="status">{error || '预计 ' + Math.ceil(remaining / 60_000) + ' 分钟后停止'}</span>
    {error ? <button type="button" className="btn btn-small btn-ghost" onClick={refreshPortalData}>刷新</button> :
      next && <button type="button" className="btn btn-small btn-secondary" disabled={pending}
        title={'本次延长至 ' + formatDateTime(new Date(next).toISOString())} onClick={extend}>
        {pending ? '正在延长…' : '延长 1 小时'}
      </button>}
  </div>
}

export function WorkspaceSchedule({ row }: { row: Snapshot }) {
  const { api, me } = usePortal()
  const [edit, setEdit] = useState<{ before: number; hours: number }>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const lock = useRef<AbortController | null>(null)
  useEffect(() => () => lock.current?.abort(), [])
  if (row.ttlMs == null || !row.canChange || row.status !== 'stopped' || !isGpuTemplate(row.slug) ||
      me?.subject.status !== 'active' || me.subject.coder_user_id !== row.owner || row.personal) return null
  const current = row.ttlMs / 3600000
  const stale = edit && edit.before !== current
  const close = () => { if (!lock.current) setEdit(undefined) }
  async function save() {
    if (!edit || lock.current || error || stale || edit.hours === current) return
    const ctrl = new AbortController()
    lock.current = ctrl
    setPending(true)
    try {
      await saveGpuSchedule(api, row.owner, row, edit.hours, ctrl.signal)
      if (!ctrl.signal.aborted) {
        setEdit(undefined)
        refreshPortalData()
      }
    } catch (e) {
      if (!ctrl.signal.aborted) setError(actionError(e))
    } finally {
      lock.current = null
      if (!ctrl.signal.aborted) setPending(false)
    }
  }

  return <div><dt>自动停止</dt><dd>
    <button type="button" className="ws-edit-time" aria-label={'修改自动停止时间，当前' + scheduleLabel(current)}
      onClick={() => { setError(''); setEdit({ before: current, hours: current }) }}>
      {scheduleLabel(current)}<Pencil size={14} aria-hidden="true" />
    </button>
    {edit && <Modal title="修改自动停止时间" description={row.name + ' · 从下次启动生效'} onClose={close} footer={<>
      <button type="button" className="btn btn-ghost" disabled={pending} onClick={close}>取消</button>
      {error || stale ? <button type="button" className="btn btn-secondary" onClick={() => { close(); refreshPortalData() }}>刷新工作区</button> :
        <button type="button" className="btn btn-primary" disabled={pending || current === edit.hours}
          onClick={() => void save()}>{pending ? '正在保存…' : '保存'}</button>}
    </>}>
      <AutoStopField hours={edit.hours} setHours={hours => setEdit({ ...edit, hours })} disabled={pending || !!stale || !!error} />
      {(error || stale) && <p role="alert" className="danger-text">{error || '设置已变化，请刷新后再确认。'}</p>}
    </Modal>}
  </dd></div>
}
