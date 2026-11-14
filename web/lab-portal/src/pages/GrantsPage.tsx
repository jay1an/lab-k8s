import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { GrantTable } from '../components/tables'
import { Alert, ErrorState, PageHeader, Section, Skeleton } from '../components/ui'
import type { GrantState } from '../api/types'
import { copy } from '../i18n/zh'

const FILTERS: Array<{ label: string; value: GrantState | 'ALL' }> = [
  { label: copy.requests.filterAll, value: 'ALL' },
  { label: '生效中', value: 'ACTIVE' },
  { label: '待生效', value: 'SCHEDULED' },
  { label: '已过期', value: 'EXPIRED' },
  { label: '已撤销', value: 'REVOKED' },
  { label: '已用尽', value: 'EXHAUSTED' },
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
        title={copy.grants.title}
        description={copy.grants.subtitle}
        actions={
          <Link className="btn btn-primary" to="/requests/new">
            {copy.grants.request}
          </Link>
        }
      />

      <Alert tone="info" title={copy.grants.howTitle}>
        {copy.grants.howBody}
      </Alert>

      <div className="filter-row" role="group" aria-label="按状态筛选授权">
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

      <Section title={copy.grants.title2} description={copy.grants.desc}>
        {state.loading ? <Skeleton lines={4} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data ? (
          <GrantTable
            items={state.data.items}
            empty={filter === 'ALL' ? copy.grants.empty : `没有${FILTERS.find((item) => item.value === filter)?.label ?? ''}的授权。`}
            emptyHint={filter === 'ALL' ? copy.grants.emptyHint : undefined}
          />
        ) : null}
      </Section>

      <Section title={copy.grants.expiryTitle}>
        <p className="muted">{copy.grants.expiryBody}</p>
      </Section>
    </>
  )
}
