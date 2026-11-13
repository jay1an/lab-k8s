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
        description="Grants widen your entitlement for a limited window. They are not reservations and do not guarantee free hardware."
        actions={
          <Link className="btn btn-primary" to="/requests/new">
            Request access
          </Link>
        }
      />

      <Alert tone="info" title="How grants work">
        An approved request issues a grant with a pool, maximum specification, window and use limit. Launching a
        workspace still runs the normal admission check: you need quota, Home ready, and real free capacity. When the
        window closes, new launches and restarts that depend on the grant are refused.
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
          Expiry blocks new launches automatically. Automatically stopping a running workload at expiry is disabled
          by default in this pilot: the Lab API records the pending reclaim and alerts admins, so a training run is not
          silently killed. Persistent Home is never removed by grant expiry.
        </p>
      </Section>
    </>
  )
}
