import type { Home, Pool, Tier } from '../api/types'
import { describePoolRequirement } from '../api/client'
import { formatBytes, formatDateTime, formatDuration, formatLimit, homeStatusLabel, poolLabel, UNKNOWN } from '../lib/format'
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
  isAdmin,
  onProvision,
  busy,
}: {
  home: Home
  isAdmin?: boolean
  onProvision?: () => void
  busy?: boolean
}) {
  const storageReady = home.status === 'READY' && home.quota.configured
  const reason = !home.quota.configured
    ? 'No Home capacity is set up for this account yet. An administrator configures it, then the storage is prepared.'
    : home.status === 'PROVISIONING'
      ? 'Storage setup is in progress. Workspaces can start once it finishes.'
      : home.status === 'FAILED'
        ? 'Home setup failed. An administrator must retry it before workspaces can start.'
        : home.status === 'SUSPENDED'
          ? 'This Home is suspended, for example while the account is on hold. Workspaces cannot start.'
          : null

  return (
    <div className="home-card">
      <div className="home-head">
        <div>
          <h2>Persistent Home</h2>
          <p className="panel-subtitle">Your personal files, kept when a workspace stops or is deleted.</p>
        </div>
        <Pill tone={homeTone(home.status)}>{homeStatusLabel(home.status)}</Pill>
      </div>

      {storageReady ? (
        <Alert tone="success" title="Home storage is ready">
          Your personal storage is set up. Starting a workspace also depends on your account status, your quota and
          access to the selected pool.
        </Alert>
      ) : (
        <Alert tone={home.status === 'FAILED' ? 'danger' : 'warning'} title="Workspace launch is blocked">
          {reason}
          {home.last_error ? (
            <span className="block-gap">
              Last error: <strong>{home.last_error.code}</strong>
              {home.last_error.message ? ` — ${home.last_error.message}` : ''}
              {home.last_error.at ? ` (${formatDateTime(home.last_error.at)})` : ''}
            </span>
          ) : null}
        </Alert>
      )}

      <dl className="stat-row">
        <div>
          <dt>Capacity</dt>
          <dd>{home.quota.configured ? formatLimit(home.quota.hard_limit_bytes) : 'Not configured'}</dd>
        </div>
        <div>
          <dt>Used</dt>
          <dd>
            {home.quota.used_bytes === null || home.quota.used_bytes === undefined ? (
              <span className="unknown">Unavailable</span>
            ) : (
              formatBytes(home.quota.used_bytes)
            )}
          </dd>
        </div>
        <div>
          <dt>Quota type</dt>
          <dd>
            {home.quota.enforce === 'project_quota'
              ? 'Project quota (hard)'
              : home.quota.enforce === 'filesystem_quota'
                ? 'Filesystem quota (hard)'
                : 'Unknown'}
          </dd>
        </div>
        <div>
          <dt>Updated</dt>
          <dd>{formatDateTime(home.updated_at)}</dd>
        </div>
      </dl>

      {isAdmin && !storageReady && onProvision ? (
        <div className="home-actions">
          <button type="button" className="btn btn-secondary" onClick={onProvision} disabled={busy || home.status === 'PROVISIONING'}>
            {busy ? 'Submitting…' : home.status === 'FAILED' ? 'Retry setup' : 'Provision Home'}
          </button>
          <span className="muted small">Submits a storage setup task. Repeated clicks do not create a second task.</span>
        </div>
      ) : null}

      <p className="home-note">
        Stop and Delete remove compute resources only. Your Home files are kept; deleting a workspace is not deleting
        your personal data.
      </p>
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
        <Pill tone={closed ? 'neutral' : 'success'}>{closed ? 'Not open' : 'Open'}</Pill>
      </header>
      <p className="pool-requirement">
        {closed
          ? pool.closed_reason ?? 'This pool is not available in this pilot.'
          : requirement === 'approval'
            ? 'Approval required for your tier'
            : 'Direct access within your quota'}
      </p>
      <dl className="pool-stats">
        <div>
          <dt>GPU model</dt>
          <dd>{pool.gpu_model && pool.gpu_model !== 'none' ? pool.gpu_model : 'None'}</dd>
        </div>
        <div>
          <dt>Allocated / total</dt>
          <dd>
            {pool.gpu_count_allocated === null || pool.gpu_count_allocated === undefined ? UNKNOWN : pool.gpu_count_allocated}
            {' / '}
            {pool.gpu_count_total === null || pool.gpu_count_total === undefined ? UNKNOWN : pool.gpu_count_total}
          </dd>
        </div>
        <div>
          <dt>Max lease</dt>
          <dd>{formatDuration(pool.max_lease_seconds ?? 0)}</dd>
        </div>
      </dl>
      <div className="pool-actions">
        <button type="button" className="btn btn-primary" onClick={() => onRequest(pool)} disabled={closed}>
          {closed ? 'Not available' : requirement === 'approval' ? 'Request access' : 'Request resources'}
        </button>
      </div>
      {!closed ? (
        <p className="pool-note">Open means requests are accepted; it does not mean GPUs are free right now.</p>
      ) : null}
    </article>
  )
}
