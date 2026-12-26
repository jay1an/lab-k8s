import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { AccessRequest, Grant } from '../api/types'
import { formatSpec } from '../api/client'
import { gpuRequestLabel, grantGPUType } from '../api/gpu'
import { grantTierView, requestTierView, tierLabel } from '../lib/gpu_display'
import { useGPUTypes } from '../hooks/useGPUTypes'
import { formatDateTime, formatDuration, grantStateLabel, poolLabel, requestStatusLabel, shortId } from '../lib/format'
import { copy } from '../i18n/zh'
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
    case 'IN_USE':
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
  empty = '还没有申请。',
  emptyHint,
  extraColumn,
  adminView = false,
}: {
  items: AccessRequest[]
  detailBase?: string
  empty?: string
  emptyHint?: ReactNode
  extraColumn?: { header: string; render: (request: AccessRequest) => ReactNode }
  adminView?: boolean
}) {
  if (items.length === 0) return <EmptyState title={empty} hint={emptyHint} />
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">{copy.requests.colRequest}</th>
            <th scope="col">{copy.requests.colPool}</th>
            <th scope="col">{copy.requests.colSpec}</th>
            <th scope="col">{copy.requests.colDuration}</th>
            <th scope="col">{copy.requests.colStatus}</th>
            {extraColumn ? <th scope="col">{extraColumn.header}</th> : null}
            <th scope="col" className="col-actions">
              <span className="sr-only">{copy.requests.colActions}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((request) => (
            <tr key={request.id}>
              <td>
                {adminView ? (
                  <span className="mono">{shortId(request.id)}</span>
                ) : (
                  <Link className="mono link" to={`${detailBase}/${request.id}`}>
                    {shortId(request.id)}
                  </Link>
                )}
                <div className="cell-sub">{formatDateTime(request.created_at)}</div>
              </td>
              <td>{poolLabel(request.pool)}</td>
              <td>{requestTierView(request) ? <><span>{tierLabel(requestTierView(request)!)}</span><div className="cell-sub">型号在创建时选择</div></> : formatSpec(request.spec)}</td>
              <td>{formatDuration(request.duration_seconds)}</td>
              <td>
                <Pill tone={requestTone(request.status)}>{requestStatusLabel(request.status)}</Pill>
              </td>
              {extraColumn ? <td>{extraColumn.render(request)}</td> : null}
              <td className="col-actions">
                {adminView ? null : (
                  <Link className="btn btn-small btn-ghost" to={`${detailBase}/${request.id}`}>
                    {copy.common.details}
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
  empty = '还没有授权。',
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
  const gpuTypes = useGPUTypes()
  if (items.length === 0) return <EmptyState title={empty} hint={emptyHint} />
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">{copy.grants.colGrant}</th>
            <th scope="col">{copy.requests.colPool}</th>
            <th scope="col">{copy.grants.colSpec}</th>
            <th scope="col">{copy.grants.colFrom}</th>
            <th scope="col">{copy.grants.colUntil}</th>
            <th scope="col">{copy.grants.colUses}</th>
            <th scope="col">{copy.grants.colState}</th>
            {extraColumn ? <th scope="col">{extraColumn.header}</th> : null}
            {actions ? (
              <th scope="col" className="col-actions">
                <span className="sr-only">{copy.grants.colActions}</span>
              </th>
            ) : null}
          </tr>
        </thead>
        <tbody>
          {items.map((grant) => (
            <tr key={grant.id}>
              <td>
                <span className="mono">{shortId(grant.id)}</span>
                {grant.workspace_id ? (
                  <div className="cell-sub mono">{copy.grants.workspaceLabel(shortId(grant.workspace_id))}</div>
                ) : null}
              </td>
              <td>{poolLabel(grant.spec.pool)}</td>
              <td>{grantTierView(grant) ? <><span>{tierLabel(grantTierView(grant)!)}</span><div className="cell-sub">{grantTierView(grant)!.extra ? `已占 ${grant.used_cards ?? '未知'} · 可用 ${grant.remaining_cards ?? '未知'}` : '型号在创建时选择'}</div></> : <>{formatSpec(grant.spec.max_spec)}{grant.spec.max_spec.gpu_standard + grant.spec.max_spec.gpu_premium > 0 ? <div className="cell-sub">{gpuRequestLabel(grantGPUType(grant), grant.spec.max_spec.gpu_standard + grant.spec.max_spec.gpu_premium, gpuTypes.get(grantGPUType(grant) ?? ''))}</div> : null}</>}</td>
              <td>{formatDateTime(grant.valid_from)}</td>
              <td>{formatDateTime(grant.valid_until)}</td>
              <td>
                {grantTierView(grant) ? <span className="muted">按有效期内卡数占用</span> : <>{copy.grants.uses(grant.uses_consumed, grant.spec.max_uses)}<div className="cell-sub">{copy.grants.concurrent(grant.spec.max_concurrent)}</div></>}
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
