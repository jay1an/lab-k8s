import { Archive, CloudUpload } from 'lucide-react'
import { useState } from 'react'
import type { HomeBackupFrequency, HomeBackupState, HomeBackupTask } from '../api/home-backup'
import { mode, useHomeBackup } from '../hooks/useHomeBackup'
import { formatDateTime } from '../lib/format'
import { BackupHistory } from './BackupHistory'
import { Alert, ErrorState, Skeleton } from './ui'

const labels: Record<HomeBackupFrequency, string> = {
  manual: '仅手动',
  hourly: '每小时',
  daily: '每天',
  weekly: '每周',
}
const taskLabels: Record<HomeBackupState, string> = {
  PENDING: '排队中',
  LEASED: '执行中',
  RUNNING: '备份中',
  READY: '已完成',
  FAILED: '失败',
}

type Backup = ReturnType<typeof useHomeBackup>

interface ScheduleProps {
  backup: Backup
  platform: boolean
  current: HomeBackupFrequency
}

function Schedule({ backup, platform, current }: ScheduleProps) {
  const { api, status, busy, targetUnavailable, save, saved } = backup
  const [draft, setDraft] = useState<HomeBackupFrequency | null>(null)
  if (!api.updateMyHomeBackupSettings) return null
  const choice = draft ?? current
  const dirty = choice !== current
  return (
    <details>
      <summary>{platform ? '额外备份设置' : '自动备份设置'}</summary>
      <div className="backup-extra">
        <select
          aria-label="备份频率"
          value={choice}
          disabled={busy}
          onChange={(event) => {
            const value = event.target.value as HomeBackupFrequency
            setDraft(value === current ? null : value)
          }}
        >
          {Object.entries(labels).map(([value, label]) => (
            <option key={value} value={value}>
              {value === 'manual' && platform ? '不额外备份' : label}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn btn-primary"
          disabled={!dirty || busy || status.loading || (targetUnavailable && choice !== 'manual')}
          onClick={async () => {
            if (await save(choice)) setDraft(null)
          }}
        >
          保存备份设置
        </button>
      </div>
      {platform && <p>此设置不影响平台每日备份。</p>}
      {saved === current && !dirty && <p role="status">备份设置已保存。</p>}
    </details>
  )
}

function Task({
  active,
  latest,
  completed,
}: {
  active: Backup['active']
  latest?: HomeBackupTask | null
  completed: boolean
}) {
  if (active)
    return (
      <span>
        {taskLabels[active.status]} · {active.trigger === 'scheduled' ? '自动' : '手动'}
        {active.created_at && ' · ' + formatDateTime(active.created_at)}
      </span>
    )
  if (latest?.status === 'FAILED')
    return <span>上次{latest.trigger === 'scheduled' ? '自动' : '手动'}备份失败，可重试</span>
  if (completed) return <span>手动备份已完成</span>
  return null
}

export function BackupSection() {
  const backup = useHomeBackup()
  const { status, active, homeReady, error, targetUnavailable, unavailable, backupNow, canSubmit, completed } =
    backup
  if (unavailable) return <Alert tone="info" title="个人磁盘备份暂不可用" />
  if (!status.data && status.loading) return <Skeleton lines={3} />
  if (!status.data || status.error) return <ErrorState error={status.error} onRetry={status.reload} />
  const { settings, records, latest } = status.data
  const { scheduled, last_confirmed_success_at: confirmed } = settings
  const daily = scheduled?.platform_daily === true
  const platform = typeof scheduled?.platform_daily === 'boolean'
  const lastDaily = Date.parse(scheduled?.last_success_at ?? '')
  const dailyLate = daily && (!Number.isFinite(lastDaily) || Date.now() - lastDaily > 30 * 3600000)
  const frequency = mode(settings)
  const schedule =
    frequency === 'manual' ? '个人备份' : (platform ? '额外备份 · ' : '自动备份 · ') + labels[frequency]

  return (
    <section className="desk-panel disk-backup">
      <header>
        <h2>
          <Archive aria-hidden="true" />
          个人盘备份
        </h2>
        <button type="button" className="btn btn-small btn-secondary" disabled={!canSubmit} onClick={backupNow}>
          <CloudUpload aria-hidden="true" />
          立即备份
        </button>
      </header>
      <div className="disk-last" role="status">
        <span>{daily ? '平台每日备份' : schedule} · NAS</span>
        {confirmed === undefined ? (
          <span>暂时无法查询上次成功时间</span>
        ) : (
          <strong>{confirmed ? '上次成功 ' + formatDateTime(confirmed) : '暂无成功记录'}</strong>
        )}
        <Task active={active} latest={latest} completed={completed} />
      </div>
      {targetUnavailable && <Alert tone="warning" title="备份目标未配置" />}
      {!homeReady && <p className="backup-note">个人盘尚未就绪</p>}
      {error ? <ErrorState error={error} compact /> : null}
      {scheduled?.state === 'failed' ? (
        <Alert tone="danger" title="定时备份失败">
          可手动重试。已有的备份会保留。
        </Alert>
      ) : (
        dailyLate && <Alert tone="warning" title="最近 30 小时未收到每日备份成功记录" />
      )}
      <BackupHistory settings={settings} records={records} latest={latest} />
      <Schedule backup={backup} platform={platform} current={frequency} />
    </section>
  )
}
