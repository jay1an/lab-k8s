import { useSearchParams } from 'react-router-dom'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import type { GPUCredits } from '../../api/credits'
import { firstMidnight, type GPUHistory, type HistoryGrain, type HistoryQuery } from '../../api/gpuHistory'
import { ApiError } from '../../api/transport'
import { Alert, Skeleton } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { useVisiblePoll } from '../../hooks/useVisiblePoll'
import { formatDateTime } from '../../lib/format'
import { grains, rangeLabel, focused, pct, ratio } from '../../lib/gpuHistory'
import { GPUPageHeader } from './GPUPageHeader'
import { GPUTrendChart } from './GPUTrendChart'
import { GPUUsageList } from './GPUUsageList'
import './gpu-history.css'

type Controls = { data: GPUHistory; loading: boolean; change: (query: HistoryQuery) => void }

function Dates({ data: v, loading, change }: Controls) {
  const grain = v.grain
  const date = (d: string) => change({ grain, date: d || undefined })
  const range = rangeLabel({ ...v.buckets[0], end: v.buckets.at(-1)!.end }, grain)
  return (
    <header>
      <div className="gpu-grain">
        <h2>集群趋势</h2>
        <div className="gpu-month-scope">
          <div role="group" aria-label="统计粒度">
            {(Object.keys(grains) as HistoryGrain[]).map((g) => (
              <button
                key={g}
                type="button"
                aria-pressed={g === grain}
                disabled={loading}
                onClick={() => change({ grain: g, date: v.date === v.today ? undefined : v.date })}
              >
                {grains[g]}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="gpu-dates">
        {v.date !== v.today && (
          <button
            type="button"
            className="btn btn-ghost btn-small"
            onClick={() => date('')}
            disabled={loading}
          >
            回到今天
          </button>
        )}
        <button
          type="button"
          className="btn btn-ghost icon-button"
          aria-label="上一时段"
          disabled={!v.previous_date || loading}
          onClick={() => date(v.previous_date)}
        >
          <ChevronLeft />
        </button>
        <label className="gpu-calendar">
          <CalendarDays aria-hidden />
          {range}
          <input
            type="date"
            value={v.date}
            aria-label="选择日期"
            min={v.first_date}
            max={v.today}
            disabled={loading}
            onClick={(e) => {
              if (e.isTrusted && e.currentTarget.showPicker) e.currentTarget.showPicker()
            }}
            onChange={(e) => {
              const el = e.currentTarget
              if (el.value && el.validity.valid) date(el.value)
            }}
          />
        </label>
        <button
          type="button"
          className="btn btn-ghost icon-button"
          aria-label="下一时段"
          disabled={!v.next_date || loading}
          onClick={() => date(v.next_date)}
        >
          <ChevronRight />
        </button>
      </div>
    </header>
  )
}

function Sampling({ data: v }: { data: GPUHistory }) {
  const b = v.selection
  const earliest = v.tracking_since && Date.parse(v.tracking_since) < firstMidnight(v)
  return (
    <div className="gpu-sampling">
      <span>
        {earliest
          ? v.first_date.replaceAll('-', '/') + ' 起可查'
          : v.tracking_since
            ? formatDateTime(v.tracking_since) + ' 起记录'
            : '等待首次采样'}
        {v.last_sample_at && <> · 最近采样 {formatDateTime(v.last_sample_at)}</>}
      </span>
      {v.fresh_cards < v.cards && (
        <span className="gpu-uncertain">当前 {v.cards - v.fresh_cards} 张卡缺少新读数</span>
      )}
      {b.allocation_known_ms < b.capacity_ms && (
        <span className="gpu-uncertain">
          分配记录覆盖率 {pct(ratio(b.allocation_known_ms, b.capacity_ms))}
        </span>
      )}
      <details>
        <summary>统计说明</summary>
        <ul>
          <li>北京时间，周一开始，每小时汇总，保留 400 天。当前时段统计到最近一次采样。</li>
          <li>利用率按各卡有效采样时长加权，分配率按已知分配状态的卡时计算。两张卡占用一小时合计两卡时。</li>
          <li>空白处没有有效读数。采样覆盖率从开始记录时算起，缺测时间不当作空闲。</li>
          {b.capacity_ms > b.allocation_known_ms && <li>部分分配状态未知，已从分配率中排除。</li>}
        </ul>
      </details>
    </div>
  )
}

export function GPUHistoryPage({ reader, id }: { reader: GPUCredits; id: string }) {
  const [params, setParams] = useSearchParams()
  const raw = params.get('grain') || 'day'
  const grain = Object.hasOwn(grains, raw) ? (raw as HistoryGrain) : 'day'
  const date = params.get('date') || undefined
  const focus = params.get('focus') || undefined
  const history = useAsync(() => reader.history({ grain, date, focus }), [reader, grain, date, focus], id, {
    clearOnError: true,
  })
  const { data: v, error, loading, reload } = history
  const denied = error instanceof ApiError && (error.status === 401 || error.status === 403)
  useVisiblePoll(reload, denied ? 0 : 30000, loading)
  if (denied) return <Alert tone="danger" title="无法查看 GPU 用量，请检查管理员权限。" />
  const change = (q: HistoryQuery) => {
    const query = new URLSearchParams({ view: 'history', grain: q.grain })
    if (q.date) query.set('date', q.date)
    if (q.focus) query.set('focus', q.focus)
    setParams(query, { replace: true, preventScrollReset: true })
  }
  // Pin the calendar date on drilldown. An automatic refresh at midnight
  // must not move a selected bar to another day.
  const choose = (start?: string) => {
    if (v) change({ grain: v.grain, date: start || v.date !== v.today ? v.date : undefined, focus: start })
  }
  return (
    <div className="desk gpu-dashboard">
      <GPUPageHeader history updated={v?.as_of} loading={loading} refresh={reload} />
      {error ? (
        <Alert
          tone="warning"
          title="暂时无法读取历史用量"
          action={
            <>
              {(date || focus) && (
                <button className="btn btn-ghost" type="button" onClick={() => change({ grain })}>
                  回到今天
                </button>
              )}
              <button className="btn btn-ghost" type="button" onClick={reload}>
                重试
              </button>
            </>
          }
        />
      ) : v ? (
        <div className="desk-col" aria-busy={loading}>
          <section className="desk-panel gpu-trend" aria-label="集群历史趋势">
            <Dates data={v} loading={loading} change={change} />
            <GPUTrendChart key={v.grain + v.date} data={v} choose={choose} loading={loading} />
            <Sampling data={v} />
          </section>
          <GPUUsageList
            data={v}
            focus={focused(v) ? v.selection.start : ''}
            choose={choose}
            loading={loading}
          />
        </div>
      ) : (
        <Skeleton lines={6} />
      )}
    </div>
  )
}
