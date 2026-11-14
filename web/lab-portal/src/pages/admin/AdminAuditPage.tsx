import { useState } from 'react'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../../components/ui'
import { formatDateTime, shortId } from '../../lib/format'
import type { AuditAction } from '../../api/types'
import { copy } from '../../i18n/zh'

const ACTIONS: AuditAction[] = [
  'request.create',
  'request.cancel',
  'request.approve',
  'request.reject',
  'grant.issue',
  'grant.revoke',
  'grant.expire',
  'reservation.create',
  'reservation.commit',
  'reservation.release',
  'reservation.expire',
  'user.tier.update',
  'user.budget.update',
  'user.status.update',
  'home.provision.request',
  'home.provision.ready',
  'home.provision.fail',
  'home.retry',
  'admission.deny',
]

export function AdminAuditPage() {
  const { api } = usePortal()
  const [action, setAction] = useState<AuditAction | 'ALL'>('ALL')
  const state = useAsync(
    () => api.adminListAudit({ action: action === 'ALL' ? undefined : [action], limit: 100 }),
    [api, action],
  )

  return (
    <>
      <PageHeader
        title={copy.admin.auditTitle}
        description={copy.admin.auditDesc}
        actions={
          <button type="button" className="btn btn-ghost" onClick={state.reload}>
            {copy.common.refresh}
          </button>
        }
      />

      <div className="toolbar">
        <select value={action} onChange={(event) => setAction(event.target.value as AuditAction | 'ALL')} aria-label="按动作筛选">
          <option value="ALL">{copy.admin.allActions}</option>
          {ACTIONS.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </div>

      <Section title={copy.admin.auditSection} description={copy.admin.auditSectionDesc}>
        {state.loading ? <Skeleton lines={6} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data && state.data.items.length === 0 ? <EmptyState title="没有符合筛选条件的审计事件" /> : null}
        {state.data && state.data.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{copy.admin.colWhen}</th>
                  <th scope="col">{copy.admin.colAction}</th>
                  <th scope="col">{copy.admin.colActor}</th>
                  <th scope="col">{copy.admin.colSubject}</th>
                  <th scope="col">{copy.admin.colResource}</th>
                  <th scope="col">{copy.admin.colDecision}</th>
                  <th scope="col">{copy.admin.colReason}</th>
                </tr>
              </thead>
              <tbody>
                {state.data.items.map((event) => (
                  <tr key={event.id}>
                    <td>{formatDateTime(event.occurred_at)}</td>
                    <td className="mono">{event.action}</td>
                    <td className="mono">{shortId(event.actor_id)}</td>
                    <td className="mono">{event.subject_id ? shortId(event.subject_id) : '—'}</td>
                    <td>
                      {event.resource_type ? event.resource_type : '—'}
                      {event.resource_id ? <div className="cell-sub mono">{shortId(event.resource_id)}</div> : null}
                    </td>
                    <td>
                      {event.decision ? (
                        <Pill tone={event.decision === 'allow' ? 'success' : event.decision === 'deny' ? 'danger' : 'neutral'}>
                          {event.decision === 'allow' ? '允许' : event.decision === 'deny' ? '拒绝' : '信息'}
                        </Pill>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="cell-reason">{event.reason || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Section>
    </>
  )
}
