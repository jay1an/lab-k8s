import { Link } from 'react-router-dom'
import { ChevronRight, ClipboardCheck, Clock3, RefreshCw } from 'lucide-react'
import type { AccessRequest, Me, RequestList } from '../api/types'
import { useAsync } from '../hooks/useAsync'
import { useVisiblePoll } from '../hooks/useVisiblePoll'
import { requestUse } from '../lib/applications'
import { formatDuration, poolLabel } from '../lib/format'
import { requestTierView } from '../lib/gpu_display'
import { usePortal } from '../portal/PortalProvider'

// Keep only the fields used on this page. Names and reasons belong on the
// approval page. A paged queue cannot tell us the exact total.
function summarize(page: RequestList, owner: string, admin: boolean) {
  const mine = []
  let others = 0
  for (const row of page.items) {
    if (row.status !== 'PENDING') continue
    if (row.subject_id === owner) {
      mine.push({
        id: row.id,
        title: describe(row),
        duration: formatDuration(row.duration_seconds),
        use: requestUse(row),
        pool: row.pool,
      })
    } else if (admin && row.subject_id) others++
    else throw new Error('无法核对申请人')
  }
  return { mine, others, more: !!page.next_cursor }
}

export function useOverviewRequests({ subject }: Me) {
  const { api } = usePortal()
  const { coder_user_id: owner, is_admin: admin } = subject
  const query = useAsync(
    async () => {
      const page = admin
        ? await api.adminListRequests({ status: ['PENDING'], limit: 12 })
        : await api.listMyRequests({ status: ['PENDING'], limit: 12 })
      return summarize(page, owner, admin)
    },
    [api, owner, admin],
    JSON.stringify([owner, admin]),
    { clearOnError: true },
  )
  useVisiblePoll(query.reload, query.data?.mine.length ? 30_000 : 60_000, query.loading)
  return query
}

function describe(row: AccessRequest) {
  const tier = requestTierView(row)
  if (!tier) return poolLabel(row.pool)
  const use = requestUse(row) === 'training' ? '单次训练' : tier.extra ? '工作区加卡' : 'GPU 工作区'
  const name = tier.tier === 'premium' ? '高级' : '标准'
  return use + ' · ' + tier.count + ' 张' + name + ' GPU'
}

interface Props {
  admin: boolean
  query: ReturnType<typeof useOverviewRequests>
}

export function OverviewRequests({ admin, query }: Props) {
  const { data, error, reload } = query
  if (error)
    return (
      <div className="desk-panel desk-inbox">
        <div role="status">暂时无法查看{admin ? '审批队列' : '申请进度'}</div>
        <button type="button" className="btn btn-small btn-secondary" onClick={reload}>
          <RefreshCw aria-hidden />
          重试
        </button>
      </div>
    )
  if (!data) return null
  const { mine, others, more } = data
  const pending = admin && (others > 0 || more)
  if (!mine.length && !pending) return null

  return (
    <section aria-label="资源申请进度" className="desk-panel desk-inbox">
      {pending && (
        <Link to="/admin/approvals" className="desk-inbox-review">
          <span className="desk-glyph">
            <ClipboardCheck aria-hidden />
          </span>
          <strong>{more ? '有待审批的资源申请' : others + ' 条资源申请待审批'}</strong>
          <span className="desk-inbox-action">
            去审批
            <ChevronRight aria-hidden />
          </span>
        </Link>
      )}
      {mine.map((row) => (
        <Link key={row.id} to={'/requests/' + encodeURIComponent(row.id)}>
          <span className="desk-glyph">
            <Clock3 aria-hidden />
          </span>
          <span className="desk-row-text">
            <strong>{row.title}</strong>
            <small>{row.duration}</small>
          </span>
          <span className="desk-inbox-action">
            待审批
            <ChevronRight aria-hidden />
          </span>
        </Link>
      ))}
    </section>
  )
}
