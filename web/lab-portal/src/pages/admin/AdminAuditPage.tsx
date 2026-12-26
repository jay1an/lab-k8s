import { useState } from 'react'
import { ChevronDown, RefreshCw } from 'lucide-react'
import { usePage } from '../../components/PageControls'
import { useMemberDirectory } from '../../hooks/useMemberDirectory'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Skeleton } from '../../components/ui'
import { formatDateTime, formatTime } from '../../lib/format'
import { auditLabels, auditGroups, isAuditAction } from './auditLabels'
import { copy } from '../../i18n/zh'
import '../overview.css'
import './admin.css'

const labels=copy.admin
export function AdminAuditPage() {
  const { api }=usePortal()
  const members = useMemberDirectory()
  const [action,setAction]=useState('')
  const [subject,setSubject]=useState('')
  const [day,setDay]=useState('')
  const {page,error,loading,reload,pager}=usePage({action,subject,day},cursor=>api.adminListAudit({
    cursor,limit:16,subject_id:subject || undefined,
    action:isAuditAction(action) ? [action] : undefined,
    from:day ? day+'T00:00:00+08:00' : undefined,
    to:day ? day+'T23:59:59.999999+08:00' : undefined,
  }))
  return <div className="desk manage">
    <PageHeader title={labels.auditTitle} actions={<button className="btn btn-ghost icon-button" disabled={loading}
      aria-label="刷新" onClick={()=>{reload();members.reload()}}><RefreshCw /></button>} />
    <div className="manage-filters audit-filters">
      <select value={action} onChange={event=>setAction(event.target.value)} aria-label="按动作筛选">
        <option value="">{labels.allActions}</option>
        {Object.entries(auditGroups).map(([group, entries]) => <optgroup key={group} label={group}>
          {Object.entries(entries).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
        </optgroup>)}
      </select>
      <select value={subject} onChange={event=>setSubject(event.target.value)} aria-label="按成员筛选">
        <option value="">全部成员</option>
        {Array.from(members.names ?? []).map(([key,value])=><option key={key} value={key}>{value}</option>)}
      </select>
      <input type="date" aria-label="按日期筛选（北京时间）" value={day} onChange={event=>setDay(event.target.value)} />
      <button type="button" className="btn btn-ghost" onClick={()=>{setAction('');setSubject('');setDay('')}} disabled={!action && !subject && !day}>重置</button>
    </div>
    {members.error ? <ErrorState error={members.error} compact onRetry={members.reload} /> : null}
    {error ? <ErrorState error={error} onRetry={reload} /> : null}
    {loading && !page && <Skeleton lines={6} />}
    {page && <section className="desk-panel audit-events" aria-label={labels.auditSection}>
      {!page.items.length && <EmptyState title="没有符合条件的审计事件" />}
      {page.items.map(entry=>{
        const actor = members.label(entry.actor_id)
        const person = entry.subject_id && entry.subject_id !== entry.actor_id ? members.label(entry.subject_id) : ''
        const decision = entry.decision
        return <details key={entry.id}>
          <summary>
            <time dateTime={entry.occurred_at}>{formatDateTime(entry.occurred_at).split(' ')[0]} {formatTime(entry.occurred_at)}</time>
            <strong>{isAuditAction(entry.action) ? auditLabels[entry.action] : entry.action}</strong>
            <span className="audit-person">{actor}{person && ' → ' + person}</span>
            <Pill tone={decision==='allow'?'success':decision==='deny'?'danger':'neutral'}>
              {decision==='allow'?'允许':decision==='deny'?'拒绝':'记录'}</Pill>
            <ChevronDown aria-hidden="true" />
          </summary>
          <dl className="audit-info">
            {entry.reason && <div><dt>说明</dt><dd>{entry.reason}</dd></div>}
            <div><dt>动作</dt><dd>{entry.action}</dd></div>
            <div><dt>操作者</dt><dd>{actor}</dd></div>
            {entry.subject_id && <div><dt>关联成员</dt><dd>{members.label(entry.subject_id)}</dd></div>}
            {entry.resource_type && <div><dt>资源</dt><dd>{entry.resource_type} {entry.resource_id}</dd></div>}
            {entry.correlation_id && <div><dt>请求编号</dt><dd>{entry.correlation_id}</dd></div>}
            <div><dt>事件编号</dt><dd>{entry.id}</dd></div>
          </dl>
        </details>
      })}
    </section>}
    {pager}
  </div>
}
