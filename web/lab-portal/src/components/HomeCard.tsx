import { Link } from 'react-router-dom'
import type { Home, Pool, Tier } from '../api/types'
import { describePoolRequirement } from '../api/client'
import { formatBytes, formatDateTime, formatDuration, formatLimit, homeStatusLabel, poolLabel, UNKNOWN } from '../lib/format'
import { copy } from '../i18n/zh'
import { Alert, Pill } from './ui'
import { Meter } from './Meter'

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
  const disk = home.disk_usage
  const location = home.storage_location
  const diskValid = Boolean(disk && (disk.status === 'fresh' || disk.status === 'stale') && disk.used_bytes != null)
  const diskFresh = Boolean(disk && disk.status === 'fresh' && disk.used_bytes != null)
  const diskStale = Boolean(disk && disk.status === 'stale' && disk.used_bytes != null)
  const diskAvailable = diskFresh ? disk?.available_bytes ?? null : null
  const diskTotal = diskFresh ? disk?.total_bytes ?? null : null
  const quotaUsed = home.quota.used_bytes ?? null
  const usageUsed = diskValid ? disk?.used_bytes ?? null : quotaUsed
  const usageObservedAt = diskValid ? disk?.observed_at ?? null : home.quota.usage_observed_at ?? null
  const usageStale = diskStale || (!diskValid && home.quota.usage_status === 'stale')
  const usageSource = diskValid ? disk?.source ?? null : home.quota.usage_source ?? null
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
        {isAdmin ? (
          <>
            <div><dt>{copy.home.targetLimit}</dt><dd>{target !== null ? formatLimit(target) : copy.home.notConfigured}</dd></div>
            <div><dt>{copy.home.actualLimit}</dt><dd>{actual !== null ? formatLimit(actual) : copy.home.actualUnknown}</dd></div>
            {requested !== null && requested !== target ? <div><dt>已批准目标</dt><dd>{formatLimit(requested)}</dd></div> : null}
          </>
        ) : (
          <div><dt>容量</dt><dd>{actual !== null ? formatLimit(actual) : target !== null ? formatLimit(target) : copy.home.notConfigured}</dd></div>
        )}
        <div>
          <dt>{copy.home.used}</dt>
          <dd>
            {usageUsed === null ? (
              <span className="unknown" title="尚无有效用量记录，不代表 0。">{copy.common.unknown}</span>
            ) : usageStale ? (
              <span>历史 {formatBytes(usageUsed)}</span>
            ) : (
              formatBytes(usageUsed)
            )}
          </dd>
        </div>
        {isAdmin ? (
        <div>
          <dt>{copy.home.quotaType}</dt>
          <dd>
            {home.quota.enforce === 'project_quota'
              ? copy.home.projectQuota
              : home.quota.enforce === 'filesystem_quota'
                ? copy.home.fsQuota
                : (home.quota.enforce as string) === 'longhorn'
                  ? 'Longhorn 文件系统（快照备份）'
                  : home.quota.enforce === 'unknown'
                    ? copy.home.enforceUnknown
                    : copy.home.unknownQuota}
          </dd>
        </div>
        ) : null}
        {isAdmin ? (
        <div>
          <dt>{copy.home.updated}</dt>
          <dd>{formatDateTime(home.updated_at)}</dd>
        </div>
        ) : null}
      </dl>

      <p className="muted small">
        {usageUsed !== null && usageObservedAt ? `${usageStale ? '上次用量采样' : '用量采样于'} ${formatDateTime(usageObservedAt)}${usageStale ? '（非实时，已过期）' : ''}` : null}
        {usageUsed === null ? '尚无有效用量记录；不代表 0，也不表示盘故障。' : null}
        {usageSource ? ` · 来源：${usageSource === 'project_quota' ? '内核项目配额' : usageSource === 'filesystem_quota' ? '文件系统配额' : usageSource === 'coder_agent' ? '工作区 Agent 文件系统采样' : usageSource}` : ''}
        {diskAvailable !== null ? ` · 可用 ${formatBytes(diskAvailable)}` : ''}
      </p>
      {diskFresh && disk?.used_bytes != null && diskTotal != null ? <Meter label="个人磁盘已用" value={disk.used_bytes} max={diskTotal} format={(value) => formatBytes(value)} unknown="暂未采集" /> : null}
      {diskStale ? (
        <p className="quota-footnote">
          历史样本：总量 {disk?.total_bytes != null ? formatBytes(disk.total_bytes) : '未知'} · 可用 {disk?.available_bytes != null ? formatBytes(disk.available_bytes) : '未知'}。
          当前可用等待新采样；不把历史可用或目标容量减历史已用当作当前磁盘。
          {disk?.total_bytes != null && actual != null && disk.total_bytes < actual * 0.9 ? ' 历史样本总量明显小于当前配置容量，可能是扩容前旧样本。' : ''}
        </p>
      ) : null}

      <div className="home-location">
        <p className="muted small"><strong>存储类型：</strong>{location?.kind === 'longhorn' ? 'Longhorn（RWX 共享卷）' : location?.kind === 'nfs' ? 'NFS（旧版兼容存储）' : '未知'}</p>
        <p className="muted small"><strong>数据位置：</strong>
          {location?.nodes && location.nodes.length > 0 ? location.nodes.map((node) => `${node.name ?? '未知节点'} · ${node.disk_path ?? '路径未知'}`).join('；') : '未知（尚未观测到副本/服务端位置）'}
        </p>
        <p className="muted small">
          {location?.observed_at ? `${location.status === 'stale' ? '上次位置观测' : '位置观测于'} ${formatDateTime(location.observed_at)}${location.status === 'stale' ? '（可能已变化）' : ''}` : '尚无有效位置观测'}
          {location?.status === 'unavailable' ? '；位置不可用' : ''}
        </p>
        <p className="muted small">NAS 仅作为整卷快照备份目标，不代表当前数据位置；备份与副本位置分别观测。</p>
      </div>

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

export function PoolCard({ pool, tier, onRequest, cpuCreateHref, authorized, gpuCreateHref, tierAvailability, cpuBlocker }: { pool: Pool; tier: Tier; onRequest: (pool: Pool) => void; cpuCreateHref?: string; authorized?: boolean; gpuCreateHref?: string; cpuBlocker?: string | null; tierAvailability?: { total?: number | null; available?: number | null; capacity_known?: boolean; registered_types?: number } }) {
  const requirement = describePoolRequirement(pool, tier)
  const closed = requirement === 'closed'
  const isCpu = pool.id === 'cpu'
  const hasGpu = !isCpu
  const isPremium = pool.id === 'gpu-premium'
  const gpuLabel = isPremium ? '高级 GPU' : '标准 GPU'
  const leaseSeconds = pool.max_lease_seconds
  const showLease = typeof leaseSeconds === 'number' && Number.isFinite(leaseSeconds) && leaseSeconds > 0
  const tierTotal = tierAvailability ? tierAvailability.total ?? null : pool.gpu_count_total
  const tierAvailable = tierAvailability
    ? (tierAvailability.capacity_known === false ? null : tierAvailability.available ?? null)
    : pool.gpu_count_total != null && pool.gpu_count_allocated != null ? pool.gpu_count_total - pool.gpu_count_allocated : null
  const available = tierAvailable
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
        {isCpu ? ` · ${copy.pools.cpuMemory}` : null}
      </p>
      {(hasGpu || showLease) ? (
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
          <p className="pool-note" role="status">{cpuBlocker} <Link to="/storage">查看个人磁盘</Link></p>
        ) : isCpu && !closed && requirement !== 'approval' && cpuCreateHref ? (
          <a className="btn btn-primary" href={cpuCreateHref}>{copy.pools.createWorkspace}</a>
        ) : !isCpu && !closed && authorized && gpuCreateHref ? (
          <>
            <a className="btn btn-primary" href={gpuCreateHref}>创建工作区</a>
            <button type="button" className="btn btn-secondary" onClick={() => onRequest(pool)}>申请额外额度</button>
          </>
        ) : (
          <button type="button" className="btn btn-primary" onClick={() => onRequest(pool)} disabled={closed}>
            {closed ? copy.pools.notAvailable : isCpu ? (requirement === 'approval' ? copy.pools.requestAccess : copy.pools.requestResources) : `申请额外${gpuLabel}`}
          </button>
        )}
      </div>
      {!closed ? <p className="pool-note">{isCpu ? copy.pools.cpuOpenNote : `基础额度可直接使用；额外卡数按等级申请，到期归还。`}</p> : null}
    </article>
  )
}
