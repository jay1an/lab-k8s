import type { HomeDiskUsage, HomeQuota } from '../api/types'
import { formatBytes, formatDateTime } from '../lib/format'
import { homeUsage } from '../lib/homeDisk'

type Props = { disk?: HomeDiskUsage; quota?: HomeQuota; capacity?: number | null; compact?: boolean }

export function PersonalDiskUsage({ disk, quota, capacity, compact }: Props) {
  const sample = homeUsage(disk, quota)
  if (compact) {
    if (!sample) return <small>容量 {formatBytes(capacity)}</small>
    if (sample.status === 'stale') return <small>上次已用 {formatBytes(sample.used)}</small>
    return (
      <small>
        {formatBytes(sample.used)} / {formatBytes(capacity)}
      </small>
    )
  }
  if (!sample)
    return (
      <div className="disk-space">
        <span>暂无用量记录</span>
      </div>
    )
  const { status, used, total, available, observed } = sample
  if (status === 'stale')
    return (
      <div className="disk-space">
        <span>
          上次已用 <b>{formatBytes(used)}</b>
        </span>
        <span>测量于 {formatDateTime(observed)}</span>
      </div>
    )
  return (
    <>
      <div className="disk-space">
        <span>
          已用 <b>{formatBytes(used)}</b>
        </span>
        {available != null && (
          <span>
            可用 <b>{formatBytes(available)}</b>
          </span>
        )}
        {observed && <span>更新于 {formatDateTime(observed)}</span>}
      </div>
      {total != null && (
        <meter aria-label="个人盘使用量" value={used} max={total} high={total * 0.9} optimum={0} />
      )}
    </>
  )
}
