import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../../components/ui'
import { formatCpuLimit, formatLimit, homeStatusLabel, tierLabel } from '../../lib/format'
import type { Tier } from '../../api/types'
import { copy } from '../../i18n/zh'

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
      <PageHeader title={copy.admin.usersTitle} description={copy.admin.usersDesc} />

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
          placeholder={copy.admin.searchPlaceholder}
          aria-label={copy.admin.searchPlaceholder}
        />
        <select value={tier} onChange={(event) => setTier(event.target.value as Tier | 'all')} aria-label="按等级筛选">
          <option value="all">{copy.admin.allTiers}</option>
          <option value="basic">基础成员</option>
          <option value="gpu">GPU 成员</option>
          <option value="advanced">全池成员</option>
        </select>
        <button type="submit" className="btn btn-secondary">
          {copy.common.search}
        </button>
      </form>

      <Section title={copy.admin.members} description={copy.admin.membersDesc}>
        {state.loading ? <Skeleton lines={5} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data && state.data.items.length === 0 ? <EmptyState title={copy.admin.noUsers} /> : null}
        {state.data && state.data.items.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">{copy.admin.colUser}</th>
                  <th scope="col">{copy.admin.colTier}</th>
                  <th scope="col">{copy.admin.colAccount}</th>
                  <th scope="col">{copy.admin.colLimits}</th>
                  <th scope="col">{copy.admin.colHome}</th>
                  <th scope="col" className="col-actions">
                    <span className="sr-only">{copy.admin.colActions}</span>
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
                          <Pill tone="warning">平台管理员</Pill>
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <Pill tone={user.subject.status === 'active' ? 'success' : 'danger'}>
                        {user.subject.status === 'active' ? copy.admin.active : copy.admin.suspended}
                      </Pill>
                    </td>
                    <td className="cell-limits">
                      {formatCpuLimit(user.limits.cpu_millicores)} · {formatLimit(user.limits.memory_bytes)}
                      <div className="cell-sub">
                        {user.limits.gpu_standard ?? '未配置'} 张标准 GPU · {user.limits.max_workspaces ?? '未配置'} 个工作区 ·{' '}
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
                        {copy.admin.manage}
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
