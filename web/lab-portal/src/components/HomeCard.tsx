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
  const target = limitBytes ?? null
  const actual = home.quota.hard_limit_bytes ?? null
  const requested = (home.quota as { requested_bytes?: number | null }).requested_bytes ?? null
  const hasHome = home.status !== 'NOT_CONFIGURED'
  const targetSet = typeof target === 'number' && target > 0
  const mismatch = hasHome && target !== null && actual !== null && target !== actual
  const storageReady = home.status === 'READY' && actual !== null && target !== null && actual === target
  const adjusting = home.status === 'PROVISIONING' && hasHome
  const reason =
    home.status === 'PROVISIONING'
      ? mismatch
        ? copy.home.adjustingBody(formatLimit(target), formatLimit(actual))
        : copy.home.processingBody
      : home.status === 'FAILED'
        ? copy.home.failed
        : home.status === 'SUSPENDED'
          ? copy.home.suspended
          : home.status === 'NOT_CONFIGURED'
            ? targetSet
              ? copy.home.limitSetNotCreated(formatLimit(target))
              : copy.home.noCapacity
            : home.status === 'READY' && mismatch
              ? copy.home.targetSavedBody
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
        <Pill tone={homeTone(home.status)}>{adjusting ? copy.home.adjustingLabel : home.status === 'PROVISIONING' ? copy.home.configuringLabel : homeStatusLabel(home.status)}</Pill>
      </div>

      {storageReady ? (
        <Alert tone="success" title={copy.home.readyTitle}>
          {copy.home.readyBody}
        </Alert>
      ) : (
        <Alert
          tone={home.status === 'FAILED' ? 'danger' : home.status === 'PROVISIONING' ? 'info' : 'warning'}
          title={
            home.status === 'PROVISIONING'
              ? copy.home.taskSubmitted
              : home.status === 'READY' && mismatch
                ? copy.home.targetSaved
                : copy.home.blockedTitle
          }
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
          <dt>{copy.home.targetLimit}</dt>
          <dd>{target !== null ? formatLimit(target) : copy.home.notConfigured}</dd>
        </div>
        <div>
          <dt>{copy.home.actualLimit}</dt>
          <dd>{actual !== null ? formatLimit(actual) : copy.home.actualUnknown}</dd>
        </div>
        {requested !== null && requested !== target ? (
          <div>
            <dt>已批准目标</dt>
            <dd>{formatLimit(requested)}</dd>
          </div>
        ) : null}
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
