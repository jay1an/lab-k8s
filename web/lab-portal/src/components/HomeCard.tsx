import type { Home, Pool, Tier } from '../api/types'
import { describePoolRequirement } from '../api/client'
import { formatBytes, formatDateTime, formatDuration, formatLimit, homeStatusLabel, poolLabel, UNKNOWN } from '../lib/format'
import { copy } from '../i18n/zh'
import { Alert, Pill } from './ui'

const homeTone = (status: Home['status']) => {
  switch (status) {
    case 'READY':
      return 'success' as const
    case 'PROVISIONING':
      return 'info' as const
    case 'FAILED':
      return 'danger' as const
    case 'SUSPENDED':
      return 'warning' as const
    default:
      return 'neutral' as const
  }
}

export function HomeCard({
  home,
  limitBytes,
  isAdmin,
  onProvision,
  busy,
}: {
  home: Home
  limitBytes?: number | null
  isAdmin?: boolean
  onProvision?: () => void
  busy?: boolean
}) {
  const storageReady = home.status === 'READY' && home.quota.configured
  const limit = home.quota.hard_limit_bytes ?? limitBytes ?? null
  const limitConfigured = home.quota.configured || (typeof limit === 'number' && limit > 0)
  const reason =
    home.status === 'PROVISIONING'
      ? copy.home.processingBody
      : home.status === 'FAILED'
        ? copy.home.failed
        : home.status === 'SUSPENDED'
          ? copy.home.suspended
          : home.status === 'NOT_CONFIGURED'
            ? limitConfigured
              ? copy.home.limitSetNotCreated(formatLimit(limit))
              : copy.home.noCapacity
            : storageReady
              ? null
              : copy.home.provisioning

  return (
    <div className="home-card">
      <div className="home-head">
        <div>
          <h2>{copy.home.title}</h2>
          <p className="panel-subtitle">{copy.home.subtitle}</p>
        </div>
        <Pill tone={homeTone(home.status)}>{homeStatusLabel(home.status)}</Pill>
      </div>

      {storageReady ? (
        <Alert tone="success" title={copy.home.readyTitle}>
          {copy.home.readyBody}
        </Alert>
      ) : (
        <Alert
          tone={home.status === 'FAILED' ? 'danger' : home.status === 'PROVISIONING' ? 'info' : 'warning'}
          title={home.status === 'PROVISIONING' ? copy.home.taskSubmitted : copy.home.blockedTitle}
        >
          {reason}
          {home.last_error ? (
            <span className="block-gap">
              {copy.home.lastError}：<strong>{home.last_error.code}</strong>
              {home.last_error.message ? ` — ${home.last_error.message}` : ''}
              {home.last_error.at ? `（${formatDateTime(home.last_error.at)}）` : ''}
            </span>
          ) : null}
        </Alert>
      )}

      <dl className="stat-row">
        <div>
          <dt>{copy.home.capacity}</dt>
          <dd>{limit !== null ? formatLimit(limit) : copy.home.notConfigured}</dd>
        </div>
        <div>
          <dt>{copy.home.used}</dt>
          <dd>
            {home.quota.used_bytes === null || home.quota.used_bytes === undefined ? (
              <span className="unknown" title="后端未提供实际用量，不代表 0。">
                {copy.common.unknown}
              </span>
            ) : (
              formatBytes(home.quota.used_bytes)
            )}
          </dd>
        </div>
        <div>
          <dt>{copy.home.quotaType}</dt>
          <dd>
            {home.quota.enforce === 'project_quota'
              ? copy.home.projectQuota
              : home.quota.enforce === 'filesystem_quota'
                ? copy.home.fsQuota
                : home.quota.enforce === 'unknown'
                  ? copy.home.enforceUnknown
                  : copy.home.unknownQuota}
          </dd>
        </div>
        <div>
          <dt>{copy.home.updated}</dt>
          <dd>{formatDateTime(home.updated_at)}</dd>
        </div>
      </dl>

      {isAdmin && !storageReady && onProvision ? (
        <div className="home-actions">
          <button type="button" className="btn btn-secondary" onClick={onProvision} disabled={busy || home.status === 'PROVISIONING'}>
            {busy ? copy.home.submitting : home.status === 'FAILED' ? copy.home.retry : copy.home.provision}
          </button>
          <span className="muted small">{copy.home.provisionNote}</span>
        </div>
      ) : null}

      <p className="home-note">{copy.home.note}</p>
    </div>
  )
}

export function PoolCard({ pool, tier, onRequest }: { pool: Pool; tier: Tier; onRequest: (pool: Pool) => void }) {
  const requirement = describePoolRequirement(pool, tier)
  const closed = requirement === 'closed'
  return (
    <article className={`pool-card${closed ? ' pool-card-closed' : ''}`}>
      <header className="pool-head">
        <h3>{poolLabel(pool.id)}</h3>
        <Pill tone={closed ? 'neutral' : 'success'}>{closed ? copy.pools.closed : copy.pools.open}</Pill>
      </header>
      <p className="pool-requirement">
        {closed
          ? pool.closed_reason ?? '该资源池在本试点未开放。'
          : requirement === 'approval'
            ? copy.pools.approval
            : copy.pools.direct}
      </p>
      <dl className="pool-stats">
        <div>
          <dt>{copy.pools.gpuModel}</dt>
          <dd>{pool.gpu_model && pool.gpu_model !== 'none' ? pool.gpu_model : copy.pools.none}</dd>
        </div>
        <div>
          <dt>{copy.pools.allocatedTotal}</dt>
          <dd>
            {pool.gpu_count_allocated === null || pool.gpu_count_allocated === undefined ? UNKNOWN : pool.gpu_count_allocated}
            {' / '}
            {pool.gpu_count_total === null || pool.gpu_count_total === undefined ? UNKNOWN : pool.gpu_count_total}
          </dd>
        </div>
        <div>
          <dt>{copy.pools.maxLease}</dt>
          <dd>{formatDuration(pool.max_lease_seconds ?? 0)}</dd>
        </div>
      </dl>
      <div className="pool-actions">
        <button type="button" className="btn btn-primary" onClick={() => onRequest(pool)} disabled={closed}>
          {closed ? copy.pools.notAvailable : requirement === 'approval' ? copy.pools.requestAccess : copy.pools.requestResources}
        </button>
      </div>
      {!closed ? <p className="pool-note">{copy.pools.openNote}</p> : null}
    </article>
  )
}
