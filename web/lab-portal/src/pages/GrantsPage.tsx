import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { GrantTable } from '../components/tables'
import { Alert, ErrorState, PageHeader, Section, Skeleton } from '../components/ui'
import type { GrantState } from '../api/types'

const FILTERS: Array<{ label: string; value: GrantState | 'ALL' }> = [
  { label: 'All', value: 'ALL' },
  { label: 'Active', value: 'ACTIVE' },
  { label: 'Scheduled', value: 'SCHEDULED' },
  { label: 'Expired', value: 'EXPIRED' },
  { label: 'Revoked', value: 'REVOKED' },
  { label: 'Exhausted', value: 'EXHAUSTED' },
]

export function GrantsPage() {
  const { api } = usePortal()
  const [filter, setFilter] = useState<GrantState | 'ALL'>('ALL')
  const state = useAsync(
    () => api.listMyGrants({ state: filter === 'ALL' ? undefined : [filter], limit: 100 }),
    [api, filter],
  )

  return (
    <>
      <PageHeader
        title="My grants"
        description="Time-limited access approved for you. A grant is not a reserved GPU."
        actions={
          <Link className="btn btn-primary" to="/requests/new">
            Request access
          </Link>
        }
      />

      <Alert tone="info" title="How grants work">
        A grant gives you access to a pool with a maximum specification and a time window. Starting a workspace still
        depends on your quota, Home being ready and free capacity. After the window closes, new launches and restarts
        that need the grant are refused.
      </Alert>

      <div className="filter-row" role="group" aria-label="Filter grants by state">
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

      <Section title="Grants" description="Newest first. Revocation is an admin action.">
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data ? (
          <GrantTable
            items={state.data.items}
            empty={filter === 'ALL' ? 'No grants yet.' : `No ${filter.toLowerCase()} grants.`}
            emptyHint="Request temporary access to the Standard GPU pool, or ask an admin for a longer lease."
          />
        ) : null}
      </Section>

      <Section title="Expiry and reclaim">
        <p className="muted">
          Expiry blocks new launches automatically. A running workspace is not stopped automatically in this pilot: an
          administrator reviews it, so a training run is not silently killed. Persistent Home is never removed by grant
          expiry.
        </p>
      </Section>
    </>
  )
}
