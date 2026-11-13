import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../../components/ui'
import { formatCpuLimit, formatLimit, homeStatusLabel, tierLabel } from '../../lib/format'
import type { Tier } from '../../api/types'

export function AdminUsersPage() {
  const { api } = usePortal()
  const [query, setQuery] = useState('')
  const [appliedQuery, setAppliedQuery] = useState('')
  const [tier, setTier] = useState<Tier | 'all'>('all')
  const state = useAsync(
    () => api.adminListUsers({ q: appliedQuery || undefined, tier: tier === 'all' ? undefined : tier, limit: 100 }),
    [api, appliedQuery, tier],
  )

  return (
    <>
      <PageHeader
        title="Users & quotas"
        description="Inspect and adjust Lab entitlements. Tier changes do not revoke existing grants, and downgrades do not silently stop running workspaces."
      />

      <form
        className="toolbar"
        onSubmit={(event) => {
          event.preventDefault()
          setAppliedQuery(query.trim())
        }}
      >
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search username or display name"
          aria-label="Search users"
        />
        <select value={tier} onChange={(event) => setTier(event.target.value as Tier | 'all')} aria-label="Filter by tier">
          <option value="all">All tiers</option>
          <option value="basic">Basic Member</option>
          <option value="gpu">GPU Member</option>
          <option value="advanced">All-Pool Member</option>
        </select>
        <button type="submit" className="btn btn-secondary">
          Search
        </button>
      </form>

      <Section title="Members" description="Quota limits are entitlement caps, not physical reservations.">
        {state.loading ? <Skeleton lines={5} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data && state.data.items.length === 0 ? <EmptyState title="No matching users" /> : null}
        {state.data && state.data.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">User</th>
                  <th scope="col">Tier</th>
                  <th scope="col">Account</th>
                  <th scope="col">Limits</th>
                  <th scope="col">Home</th>
                  <th scope="col" className="col-actions">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {state.data.items.map((user) => (
                  <tr key={user.subject.coder_user_id}>
                    <td>
                      <Link className="link" to={`/admin/users/${user.subject.coder_user_id}`}>
                        {user.subject.display_name ?? user.subject.username}
                      </Link>
                      <div className="cell-sub">@{user.subject.username}</div>
                    </td>
                    <td>
                      {tierLabel(user.subject.tier)}
                      {user.subject.is_admin ? (
                        <div>
                          <Pill tone="warning">Platform Admin</Pill>
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <Pill tone={user.subject.status === 'active' ? 'success' : 'danger'}>
                        {user.subject.status === 'active' ? 'Active' : 'Suspended'}
                      </Pill>
                    </td>
                    <td className="cell-limits">
                      {formatCpuLimit(user.limits.cpu_millicores)} · {formatLimit(user.limits.memory_bytes)}
                      <div className="cell-sub">
                        {user.limits.gpu_standard ?? 'NC'} standard GPU · {user.limits.max_workspaces ?? 'NC'} workspaces ·{' '}
                        {formatLimit(user.limits.home_bytes)} Home
                      </div>
                    </td>
                    <td>
                      <Pill tone={user.home.status === 'READY' ? 'success' : user.home.status === 'FAILED' ? 'danger' : 'warning'}>
                        {homeStatusLabel(user.home.status)}
                      </Pill>
                    </td>
                    <td className="col-actions">
                      <Link className="btn btn-small btn-ghost" to={`/admin/users/${user.subject.coder_user_id}`}>
                        Manage
                      </Link>
                    </td>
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
