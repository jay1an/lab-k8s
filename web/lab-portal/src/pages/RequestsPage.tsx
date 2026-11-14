import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { RequestTable } from '../components/tables'
import { ErrorState, PageHeader, Section, Skeleton } from '../components/ui'
import type { RequestStatus } from '../api/types'
import { copy } from '../i18n/zh'

const FILTERS: Array<{ label: string; value: RequestStatus | 'ALL' }> = [
  { label: copy.requests.filterAll, value: 'ALL' },
  { label: copy.requests.filterPending, value: 'PENDING' },
  { label: copy.requests.filterApproved, value: 'APPROVED' },
  { label: copy.requests.filterRejected, value: 'REJECTED' },
  { label: copy.requests.filterCancelled, value: 'CANCELLED' },
  { label: copy.requests.filterExpired, value: 'EXPIRED' },
]

export function RequestsPage() {
  const { api } = usePortal()
  const [filter, setFilter] = useState<RequestStatus | 'ALL'>('ALL')
  const state = useAsync(
    () => api.listMyRequests({ status: filter === 'ALL' ? undefined : [filter], limit: 100 }),
    [api, filter],
  )

  return (
    <>
      <PageHeader
        title={copy.requests.title}
        description={copy.requests.subtitle}
        actions={
          <Link className="btn btn-primary" to="/requests/new">
            {copy.requests.new}
          </Link>
        }
      />

      <div className="filter-row" role="group" aria-label="按状态筛选申请">
        {FILTERS.map((item) => (
          <button
            key={item.value}
            type="button"
            className={`chip${filter === item.value ? ' chip-active' : ''}`}
            aria-pressed={filter === item.value}
            onClick={() => setFilter(item.value)}
          >
            {item.label}
          </button>
        ))}
      </div>

      <Section title={copy.requests.listTitle} description={copy.requests.listDesc}>
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data ? (
          <RequestTable
            items={state.data.items}
            empty={filter === 'ALL' ? copy.requests.empty : `没有${FILTERS.find((item) => item.value === filter)?.label ?? ''}的申请。`}
            emptyHint={filter === 'ALL' ? copy.requests.emptyHint : undefined}
          />
        ) : null}
      </Section>
    </>
  )
}
