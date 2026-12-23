import type { HomeDiskUsage } from '../api/types'
import { formatBytes, formatDateTime } from '../lib/format'

type Props = { disk?: HomeDiskUsage; capacity?: number | null; compact?: boolean }

function size(n: number | null | undefined): n is number {
  return n != null && Number.isSafeInteger(n) && n >= 0
}

// A stopped workspace can have a dated measurement from before a resize.
// Never combine that measurement with today's capacity to infer free space.
export function PersonalDiskUsage({ disk, capacity, compact }: Props) {
  const used = disk?.used_bytes
  const total = disk?.total_bytes
  const free = disk?.available_bytes
  const observed = disk?.observed_at
  const measured = !!observed && Number.isFinite(Date.parse(observed))
  const valid = size(used) && (total == null || (size(total) && total > 0 && used <= total))
  const current = valid && disk?.status === 'fresh'
  const previous = valid && disk?.status === 'stale' && measured
  if (compact) return <small>{current ? formatBytes(used) + ' / ' + formatBytes(capacity) :
    previous ? '上次已用 ' + formatBytes(used) : '容量 ' + formatBytes(capacity)}</small>
  if (!current) return <div className="disk-space">
    {previous ? <>
      <span>上次已用 <b>{formatBytes(used)}</b></span>
      <span>测量于 {formatDateTime(observed)}</span>
    </> : <span>暂无用量记录</span>}
  </div>
  return <>
    <div className="disk-space">
      <span>已用 <b>{formatBytes(used)}</b></span>
      {size(free) && size(total) && used + free <= total && <span>可用 <b>{formatBytes(free)}</b></span>}
      {measured && <span>更新于 {formatDateTime(observed)}</span>}
    </div>
    {size(total) && <meter aria-label="个人盘使用量" value={used} max={total} high={total * .9} optimum={0} />}
  </>
}
