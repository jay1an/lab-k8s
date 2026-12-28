import type { Home } from '../api/types'
import { formatBytes, formatDateTime, formatLimit, homeStatusLabel } from '../lib/format'
import { hasReadyHome, homeUsage } from '../lib/homeDisk'
import { copy } from '../i18n/zh'
import { Alert, Pill } from './ui'
import { Meter } from './Meter'

const labels = copy.home

function statusNotice(home: Home, target: number | null, actual: number | null) {
  const mismatch = target !== null && actual !== null && target !== actual
  switch (home.status) {
    case 'READY':
      if (!hasReadyHome(home) || (target != null && actual == null)) break
      if (mismatch) return { tone: 'warning', title: labels.targetSaved, body: labels.targetSavedBody } as const
      return { tone: 'success', title: labels.readyTitle, body: labels.readyBody } as const
    case 'PROVISIONING':
      return {
        tone: 'info',
        title: labels.taskSubmitted,
        body: mismatch ? labels.adjustingBody(formatLimit(target), formatLimit(actual)) : labels.processingBody,
      } as const
    case 'FAILED':
      return { tone: 'danger', title: labels.blockedTitle, body: labels.failed } as const
    case 'SUSPENDED':
      return { tone: 'warning', title: labels.blockedTitle, body: labels.suspended } as const
    case 'NOT_CONFIGURED':
      return {
        tone: 'warning',
        title: labels.blockedTitle,
        body: target && target > 0 ? labels.limitSetNotCreated(formatLimit(target)) : labels.noCapacity,
      } as const
  }
  return { tone: 'warning', title: labels.blockedTitle, body: labels.provisioning } as const
}

const enforcement = {
  project_quota: labels.projectQuota,
  filesystem_quota: labels.fsQuota,
  longhorn: 'Longhorn 文件系统',
  unknown: labels.enforceUnknown,
}

function usageSourceName(source: string) {
  switch (source) {
    case 'project_quota':
      return '内核项目配额'
    case 'filesystem_quota':
      return '文件系统配额'
    case 'coder_agent':
      return '工作区 Agent 文件系统采样'
    default:
      return source
  }
}

export function HomeCard({
  home,
  limitBytes,
  isAdmin,
  embedded,
  onProvision,
  busy,
}: {
  home: Home
  limitBytes?: number | null
  isAdmin?: boolean
  embedded?: boolean
  onProvision?: () => void
  busy?: boolean
}) {
  const target = limitBytes ?? null
  const actual = home.quota.hard_limit_bytes ?? null
  const requested = home.quota.requested_bytes ?? null
  const sample = homeUsage(home.disk_usage, home.quota)
  const location = home.storage_location
  const diskFresh = sample?.status === 'fresh'
  const diskStale = sample?.status === 'stale'
  const diskAvailable = diskFresh ? sample.available : null
  const usageUsed = sample?.used ?? null
  const usageObservedAt = sample?.observed
  const usageSource = sample?.source
  const waiting =
    home.status === 'NOT_CONFIGURED' ||
    (actual == null && (home.status === 'PROVISIONING' || home.status === 'FAILED'))
  const showUsage = !waiting || sample != null
  const notice = statusNotice(home, target, actual)
  const storageReady = hasReadyHome(home) && (target == null || actual === target)
  const showError = home.status === 'FAILED' && home.last_error
  const state = home.status === 'READY' && !hasReadyHome(home) ? 'PROVISIONING' : home.status
  const pill =
    state === 'PROVISIONING'
      ? actual === null
        ? labels.configuringLabel
        : labels.adjustingLabel
      : homeStatusLabel(state)
  return (
    <div className="home-card">
      {!embedded && (
        <div className="home-head">
          <div>
            <h2>{labels.title}</h2>
            <p className="panel-subtitle">{labels.subtitle}</p>
          </div>
          <Pill tone={notice.tone}>{pill}</Pill>
        </div>
      )}

      {(!embedded || !storageReady) && (
        <Alert tone={notice.tone} title={notice.title}>
          {notice.body}
          {showError && (
            <span className="block-gap">
              {labels.lastError}：<strong>{showError.code}</strong>
              {showError.message ? ' — ' + showError.message : ''}
              {showError.at ? '（' + formatDateTime(showError.at) + '）' : ''}
            </span>
          )}
        </Alert>
      )}

      <dl className="stat-row">
        {isAdmin ? (
          <>
            <div>
              <dt>{labels.targetLimit}</dt>
              <dd>{target !== null ? formatLimit(target) : labels.notConfigured}</dd>
            </div>
            {!waiting && (
              <div>
                <dt>{labels.actualLimit}</dt>
                <dd>{actual !== null ? formatLimit(actual) : labels.actualUnknown}</dd>
              </div>
            )}
            {requested !== null && requested !== target ? (
              <div>
                <dt>已批准目标</dt>
                <dd>{formatLimit(requested)}</dd>
              </div>
            ) : null}
          </>
        ) : (
          <div>
            <dt>容量</dt>
            <dd>
              {actual !== null
                ? formatLimit(actual)
                : target !== null
                  ? formatLimit(target)
                  : labels.notConfigured}
            </dd>
          </div>
        )}
        {showUsage && (
          <div>
            <dt>{labels.used}</dt>
            <dd>
              {usageUsed === null ? (
                <span className="unknown" title="尚无有效用量记录，不代表 0。">
                  {copy.common.unknown}
                </span>
              ) : diskStale ? (
                <span>历史 {formatBytes(usageUsed)}</span>
              ) : (
                formatBytes(usageUsed)
              )}
            </dd>
          </div>
        )}
        {isAdmin && !waiting ? (
          <div>
            <dt>{labels.quotaType}</dt>
            <dd>
              {home.quota.enforce ? (enforcement[home.quota.enforce] ?? labels.unknownQuota) : labels.unknownQuota}
            </dd>
          </div>
        ) : null}
        {isAdmin ? (
          <div>
            <dt>{labels.updated}</dt>
            <dd>{formatDateTime(home.updated_at)}</dd>
          </div>
        ) : null}
      </dl>

      {showUsage && (
        <p className="muted small">
          {usageUsed !== null && usageObservedAt
            ? `${diskStale ? '上次用量采样' : '用量采样于'} ${formatDateTime(usageObservedAt)}${diskStale ? '（非实时，已过期）' : ''}`
            : null}
          {usageUsed === null ? '暂时无法获取磁盘用量。' : null}
          {usageSource ? ` · 来源：${usageSourceName(usageSource)}` : ''}
          {diskAvailable !== null ? ` · 可用 ${formatBytes(diskAvailable)}` : ''}
        </p>
      )}
      {diskFresh && sample.total != null ? (
        <Meter
          label="个人磁盘已用"
          value={sample.used}
          max={sample.total}
          format={(value) => formatBytes(value)}
          unknown="暂未采集"
        />
      ) : null}
      {diskStale && sample.total != null ? (
        <p className="quota-footnote">
          历史样本：总量 {formatBytes(sample.total)} · 可用{' '}
          {sample.available != null ? formatBytes(sample.available) : '未知'}。 当前可用等待新采样。
          {actual != null && sample.total < actual * 0.9
            ? ' 历史样本总量明显小于当前配置容量，可能是扩容前旧样本。'
            : ''}
        </p>
      ) : null}

      {!waiting && (
        <div className="home-location">
          <p className="muted small">
            <strong>存储类型：</strong>
            {location?.kind === 'longhorn'
              ? 'Longhorn（RWX 共享卷）'
              : location?.kind === 'nfs'
                ? 'NFS（旧版兼容存储）'
                : '未知'}
          </p>
          <p className="muted small">
            <strong>数据位置：</strong>
            {location?.nodes && location.nodes.length > 0
              ? location.nodes
                  .map((node) => `${node.name ?? '未知节点'} · ${node.disk_path ?? '路径未知'}`)
                  .join('；')
              : '暂未获取'}
          </p>
          <p className="muted small">
            {location?.observed_at
              ? `${location.status === 'stale' ? '上次位置观测' : '位置观测于'} ${formatDateTime(location.observed_at)}${location.status === 'stale' ? '（可能已变化）' : ''}`
              : '等待更新存储位置'}
          </p>
        </div>
      )}

      {isAdmin && !storageReady && onProvision ? (
        <div className="home-actions">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onProvision}
            disabled={busy || home.status === 'PROVISIONING'}
          >
            {busy ? labels.submitting : home.status === 'FAILED' ? labels.retry : labels.provision}
          </button>
          <span className="muted small">{labels.provisionNote}</span>
        </div>
      ) : null}

      {!embedded && <p className="home-note">{labels.note}</p>}
    </div>
  )
}
