import { textLimit } from '../../lib/applications'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import { useMemberDirectory } from '../../hooks/useMemberDirectory'
import { useGPUTypes } from '../../hooks/useGPUTypes'
import { usePortal } from '../../portal/PortalProvider'
import { usePage } from '../../components/PageControls'
import { useActivityRefresh } from '../../components/ActivityList'
import { GrantActivity, grantFilters, grantSummary } from '../../components/GrantActivity'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Skeleton } from '../../components/ui'
import type { Grant, GrantState } from '../../api/types'
import { copy } from '../../i18n/zh'
import { formatDateTime } from '../../lib/format'
import { refreshPortalData } from '../../lib/refresh'
import './admin.css'

const labels = copy.admin
function cancellable(item: Grant) {
  if (item.revoked_at) return false
  if (item.state === 'IN_USE') return item.spec.gpu_scope === 'training'
  return ['ACTIVE','SCHEDULED'].includes(item.state) && Date.parse(item.valid_until) > Date.now()
}

export function AdminGrantsPage() {
  const { api } = usePortal()
  const [filter,setFilter] = useState<GrantState|'ALL'>('ACTIVE')
  const [person,setPerson] = useState('')
  const [selected,setSelected] = useState<Grant>()
  const [reason,setReason] = useState('')
  const note = textLimit(reason)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState<unknown>(null)
  const [notice,setNotice] = useState('')
  const lock = useRef(false)
  const members = useMemberDirectory()
  const types = useGPUTypes()
  const query = usePage({person,filter},cursor=>api.adminListGrants({
    state:filter === 'ALL' ? undefined : [filter],subject_id:person || undefined,cursor,limit:12,
  }))
  useActivityRefresh(query.reload)
  const rows=query.page?.items.filter(item=>(filter==='ALL' || item.state===filter) && (!person || item.subject_id===person))
  const canRevoke=selected && rows?.some(item=>item.id===selected.id && item.subject_id===selected.subject_id && cancellable(item))
  const revoke=async () => {
    if (!selected || !canRevoke || lock.current || !reason.trim() || note.excess > 0) return
    lock.current=true
    setBusy(true)
    setError(null)
    try {
      const updated=await api.revokeGrant(selected.id,reason.trim(),crypto.randomUUID())
      if (updated.id!==selected.id || updated.subject_id!==selected.subject_id || updated.state!=='REVOKED') {
        throw new Error('未确认撤销结果')
      }
      setNotice('已撤销 '+members.label(updated.subject_id)+' 的授权')
      setSelected(undefined)
      setReason('')
      refreshPortalData()
    } catch (failure) {
      setError(failure)
      query.reload()
    } finally {
      lock.current=false
      setBusy(false)
    }
  }
  return <div className="desk activity manage">
    <PageHeader title={labels.grantsTitle} actions={<>
      <select className="grant-member" value={person} onChange={event=>{setPerson(event.target.value);setNotice('')}} aria-label="按成员筛选">
        <option value="">全部成员</option>
        {Array.from(members.names ?? []).map(([key,value])=><option key={key} value={key}>{value}</option>)}
      </select>
      <button type="button" className="btn btn-ghost icon-button" aria-label="刷新" disabled={query.loading}
        onClick={()=>{query.reload();members.reload()}}><RefreshCw /></button>
    </>}/>
    {notice && <Alert tone="success" title={notice} />}
    <div className="activity-tabs" role="group" aria-label="按状态筛选授权">
      {grantFilters.map(({value,label})=><button key={value} type="button" aria-pressed={value===filter}
        onClick={()=>{setFilter(value);setNotice('')}}>{label}</button>)}
    </div>
    {members.error ? <ErrorState error={members.error} compact onRetry={members.reload} /> : null}
    {query.loading && !query.page && <Skeleton lines={5} />}
    {query.error ? <ErrorState error={query.error} onRetry={query.reload} /> : null}
    {rows && <section className="desk-panel activity-list" aria-label={labels.grantsSection}>
      {rows.length ? rows.map(item=><article key={item.id}>
        <GrantActivity item={item} types={types} member={<Link className="grant-owner" to={'/admin/users/'+item.subject_id}>
          {members.label(item.subject_id)}</Link>}>
          <details className="grant-ids"><summary>记录信息</summary>
            <p>授权编号　{item.id}</p>
            {item.request_id && <p>申请编号　{item.request_id}</p>}
            {item.workspace_id && <p>工作区　{item.workspace_id}</p>}
          </details>
          {cancellable(item) && <button type="button" className="btn btn-small btn-secondary" disabled={query.loading}
            onClick={()=>{setSelected(item);setReason('');setNotice('');setError(null)}}>{labels.revoke}</button>}
        </GrantActivity>
      </article>) : <EmptyState title={filter==='ALL'?'还没有授权':'暂无'+grantFilters.find(f=>f.value===filter)?.label+'的授权'}/>}
    </section>}
    {query.pager}
    {selected && <Modal title={labels.revokeTitle}
      description={members.label(selected.subject_id)+' · '+grantSummary(selected)}
      onClose={()=>{if(!busy)setSelected(undefined)}}
      footer={<>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={()=>setSelected(undefined)}>{copy.common.cancel}</button>
        <button type="button" className="btn btn-danger" disabled={busy || !canRevoke || query.loading || !reason.trim() || note.excess > 0} onClick={revoke}>
          {busy ? labels.revoking : labels.revokeSubmit}
        </button>
      </>}>
      <p>{selected.run_deadline ? '任务最迟结束时间' : selected.spec.gpu_scope === 'training' ? '最迟开始时间' : '原到期时间'}　{formatDateTime(selected.run_deadline ?? selected.valid_until)}</p>
      <Field label={labels.revokeReason} required hint={note.hint}>
        <textarea rows={3} aria-invalid={note.excess > 0} value={reason} onChange={event=>setReason(event.target.value)} disabled={busy}/>
      </Field>
      <p>{selected.state === 'IN_USE' ? '撤销后，这次训练将停止。' :
        selected.spec.gpu_scope === 'training' ? '撤销后，这次授权不能再用于训练。' :
        '依赖该授权的 GPU 任务可能中止。工作区下次启动时会重新检查额度。'}</p>
      {!query.loading && !canRevoke && <Alert tone="warning" title="授权状态已变更，请返回列表核对。" />}
      {error ? <ErrorState error={error} compact /> : null}
    </Modal>}
  </div>
}
