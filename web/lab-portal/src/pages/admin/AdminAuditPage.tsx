import { useState } from 'react'
import { ChevronDown, RefreshCw } from 'lucide-react'
import { usePage } from '../../components/PageControls'
import { useMemberDirectory } from '../../hooks/useMemberDirectory'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Skeleton } from '../../components/ui'
import { formatDateTime, formatTime } from '../../lib/format'
import { trainingStatus } from '../../api/training'
import type { AuditAction } from '../../api/types'
import { copy } from '../../i18n/zh'
import '../overview.css'
import './admin.css'

const labels=copy.admin
const events:Record<string,string> = {
  'request.create':'提交申请', 'request.cancel':'撤回申请', 'request.approve':'批准申请', 'request.reject':'拒绝申请',
  'grant.issue':'签发授权', 'grant.revoke':'撤销授权', 'grant.expire':'授权过期',
  'reservation.create':'预留资源', 'reservation.commit':'分配资源', 'reservation.release':'释放资源',
  'reservation.expire':'预留到期','reservation.release.never_created':'释放未启动工作区的预留',
  'user.tier.update':'变更成员等级', 'user.budget.update':'变更额度','user.gpu_limit.update':'变更显卡额度',
  'user.status.update':'变更账号状态', 'user.admin.grant':'授予管理权限','user.admin.revoke':'撤销管理权限',
  'member.create':'创建账号', 'member.link':'首次登录门户',
  'member.password.request':'申请重置密码', 'member.password.reset':'重置成员密码',
  'home.provision.request':'配置个人盘','home.provision.ready':'个人盘就绪', 'home.provision.fail':'个人盘配置失败',
  'home.retry':'重试个人盘配置', 'home.resize.request':'调整个人盘容量',
  'home.migration.begin':'开始迁移个人盘','home.migration.switch':'切换个人盘','home.migration.abort':'终止个人盘迁移',
  'binding.register':'登记工作区','binding.conflict':'工作区登记冲突','admission.deny':'拒绝启动','ledger.reconcile':'核对资源',
  ...Object.fromEntries(Object.entries(trainingStatus).map(([status,name])=>['training.'+status,'GPU 任务 · '+name])),
}

export function AdminAuditPage() {
  const { api }=usePortal()
  const members = useMemberDirectory()
  const [action,setAction]=useState('')
  const [subject,setSubject]=useState('')
  const [day,setDay]=useState('')
  const {page,error,loading,reload,pager}=usePage({action,subject,day},cursor=>api.adminListAudit({
    cursor,limit:16,subject_id:subject || undefined,
    action:action ? [action as AuditAction] : undefined,
    from:day ? day+'T00:00:00+08:00' : undefined,
    to:day ? day+'T23:59:59.999999+08:00' : undefined,
  }))
  return <div className="desk manage">
    <PageHeader title={labels.auditTitle} actions={<button className="btn btn-ghost icon-button" disabled={loading}
      aria-label="刷新" onClick={()=>{reload();members.reload()}}><RefreshCw /></button>} />
    <div className="manage-filters audit-filters">
      <select value={action} onChange={event=>setAction(event.target.value)} aria-label="按动作筛选">
        <option value="">{labels.allActions}</option>
        {Object.entries(events).map(([key,value])=><option key={key} value={key}>{value}</option>)}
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
            <strong>{Object.hasOwn(events,entry.action) ? events[entry.action] : entry.action}</strong>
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
