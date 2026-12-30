import { Link } from 'react-router-dom'
import type { Pool } from '../api/types'
import { formatDuration, poolLabel, UNKNOWN } from '../lib/format'
import { copy } from '../i18n/zh'
import { Pill } from './ui'

export function PoolCard({
  pool,
  onRequest,
  cpuCreateHref,
  authorized,
  gpuCreateHref,
  tierAvailability,
  cpuBlocker,
}: {
  pool: Pool
  onRequest: (pool: Pool) => void
  cpuCreateHref?: string
  authorized?: boolean
  gpuCreateHref?: string
  cpuBlocker?: string | null
  tierAvailability?: {
    total?: number | null
    available?: number | null
    capacity_known?: boolean
    registered_types?: number
  }
}) {
  const closed = !pool.open
  const isCpu = pool.id === 'cpu'
  const hasGpu = !isCpu
  const isPremium = pool.id === 'gpu-premium'
  const gpuLabel = isPremium ? '高级 GPU' : '标准 GPU'
  const leaseSeconds = pool.max_lease_seconds
  const showLease = typeof leaseSeconds === 'number' && Number.isFinite(leaseSeconds) && leaseSeconds > 0
  const tierTotal = tierAvailability ? (tierAvailability.total ?? null) : pool.gpu_count_total
  const tierAvailable = tierAvailability
    ? tierAvailability.capacity_known === false
      ? null
      : (tierAvailability.available ?? null)
    : pool.gpu_count_total != null && pool.gpu_count_allocated != null
      ? pool.gpu_count_total - pool.gpu_count_allocated
      : null
  const available = tierAvailable
  return (
    <article className={`pool-card${closed ? ' pool-card-closed' : ''}`}>
      <header className="pool-head">
        <h3>{poolLabel(pool.id)}</h3>
        <Pill tone={closed ? 'neutral' : 'success'}>{closed ? copy.pools.closed : copy.pools.open}</Pill>
      </header>
      <p className="pool-requirement">
        {closed
          ? (pool.closed_reason ?? '该资源池在本试点未开放。')
          : !isCpu && !authorized
            ? copy.pools.approval
            : copy.pools.direct}
        {isCpu ? ` · ${copy.pools.cpuMemory}` : null}
      </p>
      {hasGpu || showLease ? (
        <dl className="pool-stats">
          {hasGpu ? (
            <>
              <div>
                <dt>可用 / 总数</dt>
                <dd>{available === null ? UNKNOWN : `${available} / ${tierTotal ?? UNKNOWN}`}</dd>
              </div>
            </>
          ) : null}
          {showLease ? (
            <div>
              <dt>{copy.pools.maxLease}</dt>
              <dd>{formatDuration(leaseSeconds)}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      <div className="pool-actions">
        {isCpu && cpuBlocker ? (
          <p className="pool-note" role="status">
            {cpuBlocker} <Link to="/storage">查看个人磁盘</Link>
          </p>
        ) : isCpu && !closed && cpuCreateHref ? (
          <a className="btn btn-primary" href={cpuCreateHref}>
            {copy.pools.createWorkspace}
          </a>
        ) : !isCpu && !closed && authorized && gpuCreateHref ? (
          <>
            <a className="btn btn-primary" href={gpuCreateHref}>
              创建工作区
            </a>
            <button type="button" className="btn btn-secondary" onClick={() => onRequest(pool)}>
              申请额外额度
            </button>
          </>
        ) : (
          <button type="button" className="btn btn-primary" onClick={() => onRequest(pool)} disabled={closed}>
            {closed
              ? copy.pools.notAvailable
              : isCpu
                ? copy.pools.requestResources
                : `申请额外${gpuLabel}`}
          </button>
        )}
      </div>
      {!closed ? (
        <p className="pool-note">
          {isCpu ? copy.pools.cpuOpenNote : `可按需申请临时用卡，到期自动归还。`}
        </p>
      ) : null}
    </article>
  )
}
