import { useEffect, useRef, useState } from 'react'
import { Pencil } from 'lucide-react'
import { actionError, autoStopOptions, saveGpuSchedule, type Snapshot } from '../api/coderWorkspaces'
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

export function WorkspaceSchedule({ row }: { row: Snapshot }) {
  const { api, me } = usePortal()
  const [edit, setEdit] = useState<{ before: number; hours: number }>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const lock = useRef<AbortController | null>(null)
  useEffect(() => () => lock.current?.abort(), [])
  if (row.ttlMs == null || !row.canChange || row.status !== 'stopped' || row.slug !== 'lab-gpu-t4' ||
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
