import { useState } from 'react'
import { firstMidnight, type GPUHistory, type HistoryBucket } from '../../api/gpuHistory'
import {
  allocation,
  axisLabel,
  bucketStatus,
  cardDuration,
  coverage,
  focused,
  pct,
  rangeLabel,
  usableBucket,
} from '../../lib/gpuHistory'

type Props = { data: GPUHistory; choose: (start?: string) => void; loading: boolean }

function Numbers({ b }: { b: HistoryBucket }) {
  return (
    <dl className="gpu-stats">
      <div>
        <dt>平均利用率</dt>
        <dd>{pct(b.utilization_percent)}</dd>
      </div>
      <div>
        <dt>显卡分配率</dt>
        <dd>{pct(allocation(b))}</dd>
      </div>
      <div>
        <dt>已分配</dt>
        <dd>{b.allocation_known_ms ? cardDuration(b.assigned_ms) : '—'}</dd>
      </div>
      <div>
        <dt>采样覆盖率</dt>
        <dd>{pct(coverage(b))}</dd>
      </div>
    </dl>
  )
}

// Separate path segments at a gap; a flat line across missing samples
// would imply continued allocation. Coordinates use one x unit per bucket.
function allocationPath(rows: HistoryBucket[]) {
  let contiguous = false
  return rows
    .map((b, i) => {
      const value = allocation(b)
      if (value === null) {
        contiguous = false
        return ''
      }
      const point = (contiguous ? 'L' : 'M') + (i + 0.5) + ' ' + (100 - value)
      contiguous = true
      return point
    })
    .join(' ')
}

function describe(v: GPUHistory, b: HistoryBucket) {
  const text = bucketStatus(v, b)
  return (
    rangeLabel(b, v.grain) +
    '，' +
    (text ||
      '利用率 ' +
        pct(b.utilization_percent) +
        '，分配率 ' +
        pct(allocation(b)) +
        '，覆盖率 ' +
        pct(coverage(b)))
  )
}

function Band({ data: v, rows }: { data: GPUHistory; rows: HistoryBucket[] }) {
  // A new installation commonly has just one real observation. Make
  // unobserved time explicit while keeping the calendar scale intact.
  const started = v.tracking_since ? Date.parse(v.tracking_since) : 0
  const first = firstMidnight(v)
  const before = rows.filter((row) => Date.parse(row.end) <= Math.max(first, started)).length
  const pending = rows.filter((row) => Date.parse(row.start) > Date.parse(v.as_of)).length
  if (!rows.some((b) => usableBucket(v, b)))
    return (
      <span className="gpu-blank" aria-hidden>
        {v.tracking_since ? '暂无有效采样' : '等待首次采样'}
      </span>
    )
  if (before >= rows.length / 2)
    return (
      <span className="gpu-blank" style={{ right: 100 - (before / rows.length) * 100 + '%' }} aria-hidden>
        {first > started ? '此段已过保留期' : '此段尚未开始记录'}
      </span>
    )
  if (pending >= rows.length / 2)
    return (
      <span className="gpu-blank" style={{ left: 100 - (pending / rows.length) * 100 + '%' }} aria-hidden>
        尚未到达
      </span>
    )
  return null
}

export function GPUTrendChart({ data: v, choose, loading }: Props) {
  const rows = v.buckets
  const [over, setOver] = useState<number>()
  const selected = focused(v)
  const preview = over === undefined ? null : rows[over]
  const latest = rows.filter((b) => usableBucket(v, b)).at(-1)
  const peek = preview || (selected ? v.selection : latest || v.selection)
  const peekLabel = bucketStatus(v, peek)
  return (
    <>
      <Numbers b={v.selection} />
      <div className="gpu-trend-key">
        <div>
          <span>利用率</span>
          <span>分配率</span>
        </div>
        {selected ? (
          <button
            className="btn btn-small btn-ghost"
            type="button"
            disabled={loading}
            onClick={() => choose()}
          >
            {rangeLabel(v.selection, v.grain)} · 取消选择
          </button>
        ) : (
          <small>选择时段查看占卡明细</small>
        )}
      </div>
      <div className="gpu-plot" role="group" aria-label="利用率与分配率" data-grain={v.grain}>
        {[0, 25, 50, 75, 100].map((tick) => (
          <div key={tick} className="gpu-gridline" style={{ bottom: tick + '%' }} aria-hidden>
            <span>{tick}%</span>
          </div>
        ))}
        <Band data={v} rows={rows} />
        <div className="gpu-columns" onMouseLeave={() => setOver(undefined)}>
          {rows.map((b, i) => {
            const enabled = usableBucket(v, b)
            const active = selected && v.selection.start === b.start
            const rate = allocation(b)
            return (
              <button
                type="button"
                key={b.start}
                aria-pressed={active}
                aria-label={describe(v, b)}
                aria-disabled={loading || !enabled}
                tabIndex={enabled ? 0 : -1}
                onMouseEnter={() => setOver(i)}
                onFocus={() => setOver(i)}
                onBlur={() => setOver(undefined)}
                onClick={() => {
                  if (enabled && !loading) choose(active ? undefined : b.start)
                }}
              >
                {b.utilization_percent !== null && (
                  <span className="gpu-column" style={{ height: b.utilization_percent + '%' }} />
                )}
                {rate !== null && <span className="gpu-point" style={{ bottom: rate + '%' }} />}
                {!enabled && <span className="gpu-gap" aria-hidden />}
              </button>
            )
          })}
        </div>
        <div className="gpu-axis" aria-hidden>
          {rows.map((b) => (
            <span key={b.start}>{axisLabel(b, v.grain)}</span>
          ))}
        </div>
        <svg aria-hidden viewBox={'0 0 ' + rows.length + ' 100'} preserveAspectRatio="none">
          <path
            d={allocationPath(rows)}
            fill="none"
            stroke="currentColor"
            vectorEffect="non-scaling-stroke"
            strokeWidth="2"
          />
        </svg>
      </div>
      <div className="gpu-peek">
        <b>{rangeLabel(peek, v.grain)}</b>
        {peekLabel ? (
          <span>{peekLabel}</span>
        ) : (
          <>
            <span>利用率 {pct(peek.utilization_percent)}</span>
            <span>分配率 {pct(allocation(peek))}</span>
            <span>覆盖率 {pct(coverage(peek))}</span>
          </>
        )}
      </div>
    </>
  )
}
