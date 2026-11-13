import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { RequestTable } from '../components/tables'
import { ErrorState, PageHeader, Section, Skeleton } from '../components/ui'
import type { RequestStatus } from '../api/types'

const FILTERS: Array<{ label: string; value: RequestStatus | 'ALL' }> = [
  { label: 'All', value: 'ALL' },
  { label: 'Pending', value: 'PENDING' },
  { label: 'Approved', value: 'APPROVED' },
  { label: 'Rejected', value: 'REJECTED' },
  { label: 'Withdrawn', value: 'CANCELLED' },
  { label: 'Expired', value: 'EXPIRED' },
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
        title="My requests"
        description="Ask for temporary access beyond your tier. The backend decides whether a request needs approval, and issues a scoped grant when approved."
        actions={
          <Link className="btn btn-primary" to="/requests/new">
            New request
          </Link>
        }
      />

      <div className="filter-row" role="group" aria-label="Filter requests by status">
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

      <Section title="Requests" description="Newest first. Open a request to see its decision and linked grant.">
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data ? (
          <RequestTable
            items={state.data.items}
            empty={filter === 'ALL' ? 'No requests yet.' : `No ${filter.toLowerCase()} requests.`}
            emptyHint={
              filter === 'ALL'
                ? 'Use “New request” to ask for a pool, GPU count or an extended lease. CPU access within quota needs no request.'
                : undefined
            }
          />
        ) : null}
      </Section>
    </>
  )
}
