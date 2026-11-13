import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { AccessRequest, Grant } from '../api/types'
import { formatSpec } from '../api/client'
import { formatDateTime, formatDuration, grantStateLabel, poolLabel, requestStatusLabel, shortId } from '../lib/format'
import { EmptyState, Pill } from './ui'
import type { Tone } from './ui'

export function requestTone(status: AccessRequest['status']): Tone {
  switch (status) {
    case 'APPROVED':
      return 'success'
    case 'PENDING':
      return 'warning'
    case 'REJECTED':
      return 'danger'
    case 'EXPIRED':
      return 'neutral'
    default:
      return 'neutral'
  }
}

export function grantTone(state: Grant['state']): Tone {
  switch (state) {
    case 'ACTIVE':
      return 'success'
    case 'SCHEDULED':
      return 'info'
    case 'EXPIRED':
    case 'EXHAUSTED':
      return 'neutral'
    default:
      return 'danger'
  }
}

export function RequestTable({
  items,
  detailBase = '/requests',
  empty = 'No requests yet.',
  emptyHint,
  extraColumn,
}: {
  items: AccessRequest[]
  detailBase?: string
  empty?: string
  emptyHint?: ReactNode
  extraColumn?: { header: string; render: (request: AccessRequest) => ReactNode }
}) {
  if (items.length === 0) return <EmptyState title={empty} hint={emptyHint} />
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Request</th>
            <th scope="col">Pool</th>
            <th scope="col">Specification</th>
            <th scope="col">Duration</th>
            <th scope="col">Status</th>
            {extraColumn ? <th scope="col">{extraColumn.header}</th> : null}
            <th scope="col" className="col-actions">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((request) => (
            <tr key={request.id}>
              <td>
                {detailBase === '/admin/approvals' ? (
                  <span className="mono">{shortId(request.id)}</span>
                ) : (
                  <Link className="mono link" to={`${detailBase}/${request.id}`}>
                    {shortId(request.id)}
                  </Link>
                )}
                <div className="cell-sub">{formatDateTime(request.created_at)}</div>
              </td>
              <td>{poolLabel(request.pool)}</td>
              <td>{formatSpec(request.spec)}</td>
              <td>{formatDuration(request.duration_seconds)}</td>
              <td>
                <Pill tone={requestTone(request.status)}>{requestStatusLabel(request.status)}</Pill>
              </td>
              {extraColumn ? <td>{extraColumn.render(request)}</td> : null}
              <td className="col-actions">
                {detailBase === '/admin/approvals' ? null : (
                  <Link className="btn btn-small btn-ghost" to={`${detailBase}/${request.id}`}>
                    Details
                  </Link>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function GrantTable({
  items,
  empty = 'No grants yet.',
  emptyHint,
  actions,
  extraColumn,
}: {
  items: Grant[]
  empty?: string
  emptyHint?: ReactNode
  actions?: (grant: Grant) => ReactNode
  extraColumn?: { header: string; render: (grant: Grant) => ReactNode }
}) {
  if (items.length === 0) return <EmptyState title={empty} hint={emptyHint} />
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">Grant</th>
            <th scope="col">Pool</th>
            <th scope="col">Maximum specification</th>
            <th scope="col">Valid from</th>
            <th scope="col">Valid until</th>
            <th scope="col">Uses</th>
            <th scope="col">State</th>
            {extraColumn ? <th scope="col">{extraColumn.header}</th> : null}
            {actions ? <th scope="col" className="col-actions"><span className="sr-only">Actions</span></th> : null}
          </tr>
        </thead>
        <tbody>
          {items.map((grant) => (
            <tr key={grant.id}>
              <td>
                <span className="mono">{shortId(grant.id)}</span>
                {grant.workspace_id ? <div className="cell-sub mono">workspace {shortId(grant.workspace_id)}</div> : null}
              </td>
              <td>{poolLabel(grant.spec.pool)}</td>
              <td>{formatSpec(grant.spec.max_spec)}</td>
              <td>{formatDateTime(grant.valid_from)}</td>
              <td>{formatDateTime(grant.valid_until)}</td>
              <td>
                {grant.uses_consumed} / {grant.spec.max_uses}
                <div className="cell-sub">max {grant.spec.max_concurrent} concurrent</div>
              </td>
              <td>
                <Pill tone={grantTone(grant.state)}>{grantStateLabel(grant.state)}</Pill>
                {grant.state === 'REVOKED' && grant.revoke_reason ? <div className="cell-sub">{grant.revoke_reason}</div> : null}
              </td>
              {extraColumn ? <td>{extraColumn.render(grant)}</td> : null}
              {actions ? <td className="col-actions">{actions(grant)}</td> : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
