import { canRevoke, RevokeGrantDialog } from './RevokeGrantDialog'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import { useMemberDirectory } from '../../hooks/useMemberDirectory'
import { useGPUTypes } from '../../hooks/useGPUTypes'
import { usePortal } from '../../portal/PortalProvider'
import { usePage } from '../../components/PageControls'
import { useActivityRefresh } from '../../components/ActivityList'
import { GrantActivity, grantFilters } from '../../components/GrantActivity'
import { Alert, EmptyState, ErrorState, PageHeader, Skeleton } from '../../components/ui'
import type { Grant, GrantState } from '../../api/types'
import { copy } from '../../i18n/zh'
import { refreshPortalData } from '../../lib/refresh'
import './admin.css'

const labels = copy.admin
export function AdminGrantsPage() {
  const { api } = usePortal()
  const [filter, setFilter] = useState<GrantState | 'ALL'>('ACTIVE')
  const [person, setPerson] = useState('')
  const [selected, setSelected] = useState<Grant>()
  const [notice, setNotice] = useState('')
  const members = useMemberDirectory()
  const types = useGPUTypes()
  const query = usePage({ person, filter }, (cursor) =>
    api.adminListGrants({
      state: filter === 'ALL' ? undefined : [filter],
      subject_id: person || undefined,
      cursor,
      limit: 12,
    }),
  )
  useActivityRefresh(query.reload)
  const rows = query.page?.items.filter(
    (item) => (filter === 'ALL' || item.state === filter) && (!person || item.subject_id === person),
  )
  return (
    <div className="desk activity manage">
      <PageHeader
        title={labels.grantsTitle}
        actions={
          <>
            <select
              className="grant-member"
              value={person}
              onChange={(event) => {
                setPerson(event.target.value)
                setNotice('')
              }}
              aria-label="按成员筛选"
            >
              <option value="">全部成员</option>
              {Array.from(members.names ?? []).map(([key, value]) => (
                <option key={key} value={key}>
                  {value}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-ghost icon-button"
              aria-label="刷新"
              disabled={query.loading}
              onClick={() => {
                query.reload()
                members.reload()
              }}
            >
              <RefreshCw />
            </button>
          </>
        }
      />
      {notice && <Alert tone="success" title={notice} />}
      <div className="activity-tabs" role="group" aria-label="按状态筛选授权">
        {grantFilters.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            aria-pressed={value === filter}
            onClick={() => {
              setFilter(value)
              setNotice('')
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {members.error ? <ErrorState error={members.error} compact onRetry={members.reload} /> : null}
      {query.loading && !query.page && <Skeleton lines={5} />}
      {query.error ? <ErrorState error={query.error} onRetry={query.reload} /> : null}
      {rows && (
        <section className="desk-panel activity-list" aria-label={labels.grantsSection}>
          {rows.length ? (
            rows.map((item) => (
              <article key={item.id}>
                <GrantActivity
                  item={item}
                  types={types}
                  member={
                    <Link className="grant-owner" to={'/admin/users/' + item.subject_id}>
                      {members.label(item.subject_id)}
                    </Link>
                  }
                >
                  <details className="grant-ids">
                    <summary>记录信息</summary>
                    <p>授权编号　{item.id}</p>
                    {item.request_id && <p>申请编号　{item.request_id}</p>}
                    {item.workspace_id && <p>工作区　{item.workspace_id}</p>}
                  </details>
                  {canRevoke(item) && (
                    <button
                      type="button"
                      className="btn btn-small btn-secondary"
                      disabled={query.loading}
                      onClick={() => {
                        setSelected(item)
                        setNotice('')
                      }}
                    >
                      {labels.revoke}
                    </button>
                  )}
                </GrantActivity>
              </article>
            ))
          ) : (
            <EmptyState
              title={
                filter === 'ALL'
                  ? '还没有授权'
                  : '暂无' + grantFilters.find((f) => f.value === filter)?.label + '的授权'
              }
            />
          )}
        </section>
      )}
      {query.pager}
      {selected && (
        <RevokeGrantDialog
          original={selected}
          current={rows?.find((item) => item.id === selected.id)}
          loading={query.loading}
          member={members.label(selected.subject_id)}
          onClose={() => setSelected(undefined)}
          onReload={query.reload}
          onRevoked={(grant) => {
            setNotice('已撤销 ' + members.label(grant.subject_id) + ' 的授权')
            setSelected(undefined)
            refreshPortalData()
          }}
        />
      )}
    </div>
  )
}
