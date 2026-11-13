import { useState } from 'react'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../../components/ui'
import { formatDateTime, shortId } from '../../lib/format'
import type { AuditAction } from '../../api/types'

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
        title="Audit log"
        description="Append-only record of decisions. The portal shows what the backend recorded; it does not compute decisions locally."
        actions={
          <button type="button" className="btn btn-ghost" onClick={state.reload}>
            Refresh
          </button>
        }
      />

      <div className="toolbar">
        <select value={action} onChange={(event) => setAction(event.target.value as AuditAction | 'ALL')} aria-label="Filter by action">
          <option value="ALL">All actions</option>
          {ACTIONS.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </div>

      <Section title="Events" description="Newest first.">
        {state.loading ? <Skeleton lines={6} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data && state.data.items.length === 0 ? <EmptyState title="No audit events for this filter" /> : null}
        {state.data && state.data.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Action</th>
                  <th scope="col">Actor</th>
                  <th scope="col">Subject</th>
                  <th scope="col">Resource</th>
                  <th scope="col">Decision</th>
                  <th scope="col">Reason</th>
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
                          {event.decision}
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
