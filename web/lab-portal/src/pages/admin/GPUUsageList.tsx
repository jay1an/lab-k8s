import { useState } from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'
import type { GPUHistory, GPUHistoryUser, HistorySpan } from '../../api/gpuHistory'
import { formatBytes, formatDuration, formatGrantPeriod } from '../../lib/format'
import { cardDuration, pct, quietEvidence, rangeLabel, ratio, usableBucket } from '../../lib/gpuHistory'

const duration = (ms: number) => (ms < 1000 ? '<1 秒' : formatDuration(Math.floor(ms / 1000)))
const memory = (bytes: number | null) => (bytes === null ? '—' : bytes === 0 ? '0 MiB' : formatBytes(bytes))

function Evidence({ span: s }: { span: HistorySpan }) {
  return (
    <li>
      <span>{formatGrantPeriod(s.start, s.observed_until)}</span>
      <span>
        {s.node} · {s.devices.map((n) => '#' + n).join('、')}
      </span>
      <span>
        峰值 {pct(s.peak_utilization_percent)} · {memory(s.peak_memory_bytes)}
      </span>
      <span>
        {s.current && <b>最近仍低负载 · </b>}
        {s.overlap_ms < Date.parse(s.observed_until) - Date.parse(s.start) && '所选时段内 '}
        {duration(s.overlap_ms)}
      </span>
    </li>
  )
}

function UsageRow({ row: u, threshold }: { row: GPUHistoryUser; threshold: number }) {
  const [open, setOpen] = useState(false)
  const name = u.display_name.trim()
  const source = u.source === 'workspace' ? '工作区' : '独立训练'
  const seen = quietEvidence(u)
  return (
    <li className="gpu-use">
      <div className="gpu-use-grid">
        <div>
          <b>{name || u.username}</b>
          <small>
            {[name && '@' + u.username, source, u.verification && '验收'].filter(Boolean).join(' · ')}
          </small>
        </div>
        <div>
          <small>已占用</small>
          {cardDuration(u.assigned_ms)}
        </div>
        <div>
          <small>平均利用率</small>
          {pct(u.utilization_percent)}
          {u.measured_ms < u.assigned_ms && <small>覆盖 {pct(ratio(u.measured_ms, u.assigned_ms))}</small>}
        </div>
        <div>
          <small>利用率低于 {threshold}%</small>
          {u.measured_ms ? cardDuration(u.low_compute_ms) : '—'}
        </div>
        <div>
          <small>显存峰值</small>
          {memory(u.peak_memory_bytes)}
        </div>
        <div>
          <small>持续低负载</small>
          {u.longest ? (
            <button
              className="gpu-quiet-toggle"
              type="button"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
              aria-label={(open ? '收起' : '查看') + ' ' + u.username + ' ' + source + '的低负载记录'}
            >
              <span>
                {u.current_count > 0 ? <b>最近仍低负载</b> : u.quiet_count + ' 次'}
                <small>最长 {duration(u.longest.overlap_ms).replaceAll(' ', '')}</small>
              </span>
              {open ? <ChevronUp /> : <ChevronDown />}
            </button>
          ) : (
            '—'
          )}
        </div>
      </div>
      {open && u.longest && (
        <div className="gpu-evidence">
          <p>
            共 {u.quiet_count} 次，所选时段内累计 {cardDuration(u.quiet_card_ms)}
            {u.quiet_count > seen.length && '，列出最近 5 次和最长一次'}
          </p>
          <ul>
            {seen.map((s, i) => (
              <Evidence span={s} key={i} />
            ))}
          </ul>
        </div>
      )}
    </li>
  )
}

function Empty({ data: v }: { data: GPUHistory }) {
  let text = '所选时段没有观测到显卡分配'
  if (!v.selection.allocation_known_ms) text = '所选时段没有有效的分配记录'
  else if (v.selection.assigned_ms > 0) text = '暂时无法确认这些显卡的使用人'
  return <p className="desk-empty">{text}</p>
}

type Props = { data: GPUHistory; focus: string; choose: (start?: string) => void; loading: boolean }
export function GPUUsageList({ data: v, focus, choose, loading }: Props) {
  const [search, setSearch] = useState('')
  const [scope, setScope] = useState('all')
  const [limit, setLimit] = useState(15)
  const match = search.trim().toLowerCase()
  const rows = v.users.filter((u) => {
    if ((scope === 'quiet' && !u.quiet_count) || (scope === 'current' && !u.current_count)) return false
    if ((scope === 'workspace' || scope === 'training') && scope !== u.source) return false
    return (u.username + ' ' + u.display_name).toLowerCase().includes(match)
  })
  const people = new Set(v.users.filter((u) => u.quiet_count > 0).map((u) => u.username)).size
  const pending = v.selection.assigned_ms - v.users.reduce((sum, u) => sum + u.assigned_ms, 0)
  return (
    <section className="desk-panel gpu-usage" aria-label="占卡明细">
      <header>
        <h2>占卡明细</h2>
        <select
          value={focus}
          aria-label="明细时段"
          disabled={loading}
          onChange={(e) => choose(e.target.value || undefined)}
        >
          <option value="">整个时段</option>
          {v.buckets
            .filter((b) => usableBucket(v, b))
            .map((b) => (
              <option key={b.start} value={b.start}>
                {rangeLabel(b, v.grain)}
              </option>
            ))}
        </select>
      </header>
      <div className="gpu-rule">
        {v.users.length > 0 && (
          <button
            type="button"
            aria-pressed={scope === 'quiet'}
            onClick={() => {
              setScope(scope === 'quiet' ? 'all' : 'quiet')
              setSearch('')
            }}
          >
            {people} 人有持续低负载记录
          </button>
        )}
        <span>
          同一任务或工作区的所有卡连续 {v.quiet_minutes} 分钟利用率低于 {v.low_percent}%，每张卡显存占用低于{' '}
          {v.low_bytes / 2 ** 20} MiB，列出供核对。
        </span>
      </div>
      {v.users.length === 0 ? (
        <Empty data={v} />
      ) : (
        <>
          <div className="gpu-use-filters">
            <input
              type="search"
              value={search}
              placeholder="搜索姓名或账号"
              aria-label="搜索姓名或账号"
              onChange={(e) => {
                setSearch(e.target.value)
                setLimit(15)
              }}
            />
            <select
              aria-label="筛选占卡记录"
              value={scope}
              onChange={(e) => {
                setScope(e.target.value)
                setLimit(15)
              }}
            >
              <option value="all">全部记录</option>
              <option value="quiet">持续低负载</option>
              <option value="current">最近仍低负载</option>
              <option value="training">独立训练</option>
              <option value="workspace">工作区</option>
            </select>
          </div>
          {rows.length ? (
            <>
              <div className="gpu-use-grid gpu-use-head" aria-hidden>
                <span>账号 · {rows.length} 条</span>
                <span>已占用</span>
                <span>平均利用率</span>
                <span>利用率低于 {v.low_percent}%</span>
                <span>显存峰值</span>
                <span>持续低负载</span>
              </div>
              <ul>
                {rows.slice(0, limit).map((u) => (
                  <UsageRow key={u.username + '/' + u.source} row={u} threshold={v.low_percent} />
                ))}
              </ul>
              {rows.length > limit && (
                <button className="btn btn-ghost" type="button" onClick={() => setLimit(limit + 15)}>
                  显示更多
                </button>
              )}
            </>
          ) : (
            <p className="desk-empty">没有符合条件的记录</p>
          )}
          {pending > 0 && <small>另有 {cardDuration(pending)} 未能确认使用人</small>}
        </>
      )}
    </section>
  )
}
