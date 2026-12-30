import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import type { CreditMember, GPUUser } from '../../api/credits'
import { CreditHistory } from '../../components/CreditHistory'
import { EmptyState } from '../../components/ui'
import {
  allowance,
  cardTime,
  overBudget,
  selectMembers,
  sortOrders,
  usageFilters,
  type UsageFilter,
  type SortOrder,
} from '../../lib/adminGPU'
import { points } from '../../lib/gpuCredits'

const roles = { student: '学生', teacher: '教师', both: '师生' }
const size = 15

function Member({ row, open }: { row: CreditMember; open: () => void }) {
  const name = row.display_name.trim()
  const total = allowance(row)
  const over = overBudget(row)
  const reserved = row.available_point_seconds < 0 && !over
  const labels = [
    name && '@' + row.username,
    row.verification ? '验收' : row.academic_role && roles[row.academic_role],
    row.is_admin && '管理员',
    row.status === 'suspended' && '已停用',
  ].filter(Boolean)
  return (
    <li className="gpu-person">
      <div>
        <Link to={'/admin/users/' + row.coder_user_id}>{name || row.username}</Link>
        <small>{labels.join(' · ')}</small>
      </div>
      <div className="gpu-row-usage">
        <small className="gpu-key">已用 / 额度</small>
        <span className={over ? 'gpu-over' : ''}>
          {points(row.used_point_seconds)} <span className="gpu-denominator">/ {total}</span>
        </span>
        {row.extra_credits > 0 && <small>含追加 {row.extra_credits} 分</small>}
      </div>
      <div>
        <small className="gpu-key">预留</small>
        {points(row.held_point_seconds)}
      </div>
      <div className={row.available_point_seconds < 0 ? 'gpu-over' : ''}>
        <small className="gpu-key">可用</small>
        {points(row.available_point_seconds)}
        {over ? <small>已超额</small> : reserved ? <small>预留后不足</small> : null}
      </div>
      <div className="gpu-row-time">
        {cardTime(row.card_seconds)}
        <small>
          {row.review_count ? (
            <span className="gpu-uncertain">{row.review_count} 笔待核对</span>
          ) : row.open_count ? (
            row.open_count + ' 笔未结算'
          ) : row.entry_count > 0 ? (
            row.entry_count + ' 笔'
          ) : null}
        </small>
      </div>
      <button
        className="btn btn-ghost btn-small"
        type="button"
        aria-label={'查看 ' + row.username + ' 的积分明细'}
        onClick={open}
      >
        明细
        <ChevronRight aria-hidden />
      </button>
    </li>
  )
}

export function GPUCreditRoster({
  members,
  period,
  pending,
}: {
  members: CreditMember[]
  period: string
  pending: GPUUser[]
}) {
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState<UsageFilter>('all')
  const [order, setOrder] = useState<SortOrder>('used')
  const [page, setPage] = useState(0)
  const [selected, select] = useState<string>()
  const member = members.find((r) => r.coder_user_id === selected)
  const rows = selectMembers(members, search, filter, order)
  const pages = Math.ceil(rows.length / size)
  const index = Math.max(0, Math.min(page, pages - 1))
  const unlinked = pending.filter((r) =>
    [r.username, r.display_name].some((s) => s.toLowerCase().includes(search.trim().toLowerCase())),
  )
  const reset = () => {
    setSearch('')
    setFilter('all')
    setPage(0)
  }
  return (
    <>
      <div className="gpu-roster-controls">
        <input
          type="search"
          placeholder="搜索姓名或账号"
          aria-label="搜索姓名或账号"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value)
            setPage(0)
          }}
        />
        <select
          aria-label="按用量筛选"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value as UsageFilter)
            setPage(0)
          }}
        >
          {Object.entries(usageFilters).map(([value, title]) => (
            <option key={value} value={value}>
              {title}
            </option>
          ))}
        </select>
        <select
          aria-label="积分排序"
          value={order}
          onChange={(e) => {
            setOrder(e.target.value as SortOrder)
            setPage(0)
          }}
        >
          {Object.entries(sortOrders).map(([value, title]) => (
            <option key={value} value={value}>
              {title}
            </option>
          ))}
        </select>
      </div>
      {rows.length === 0 ? (
        <EmptyState
          title={members.length ? '没有匹配的账号' : '该范围内没有已登录的账号'}
          action={
            (search || filter !== 'all') && (
              <button type="button" className="btn btn-ghost" onClick={reset}>
                清空筛选
              </button>
            )
          }
        />
      ) : (
        <>
          <div className="gpu-roster-head" aria-hidden>
            <span>账号 · {rows.length} 人</span>
            <span>已用 / 额度（分）</span>
            <span>预留（分）</span>
            <span>可用（分）</span>
            <span>累计用卡</span>
          </div>
          <ul className="gpu-roster" aria-label="账号积分">
            {rows.slice(index * size, (index + 1) * size).map((row) => (
              <Member key={row.coder_user_id} row={row} open={() => select(row.coder_user_id)} />
            ))}
          </ul>
          {pages > 1 && (
            <nav className="credit-month" aria-label="账号翻页">
              <button
                type="button"
                className="btn btn-secondary btn-small"
                disabled={!index}
                onClick={() => setPage(index - 1)}
              >
                <ChevronLeft aria-hidden />
                上一页
              </button>
              <span>
                {index + 1} / {pages}
              </span>
              <button
                type="button"
                className="btn btn-secondary btn-small"
                disabled={index + 1 >= pages}
                onClick={() => setPage(index + 1)}
              >
                下一页
                <ChevronRight aria-hidden />
              </button>
            </nav>
          )}
        </>
      )}
      {unlinked.length > 0 && filter === 'all' && (
        <details className="gpu-pending">
          <summary>待首次登录 · {unlinked.length} 位学生，暂无账单</summary>
          <ul>
            {unlinked.map((r) => (
              <li key={r.username}>
                {r.display_name} @{r.username}
              </li>
            ))}
          </ul>
        </details>
      )}
      {member && (
        <CreditHistory
          key={member.coder_user_id}
          owner={member.coder_user_id}
          username={member.username}
          initialPeriod={period}
          close={() => select(undefined)}
        />
      )}
    </>
  )
}
