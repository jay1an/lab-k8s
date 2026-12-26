import { useState } from 'react'
import type { HomeBackupSettings, HomeBackupTask, HomeScheduledState } from '../api/home-backup'
import { useAsync } from '../hooks/useAsync'
import { loadHistory, mode } from '../hooks/useHomeBackup'
import { formatDateTime } from '../lib/format'
import { usePortal } from '../portal/PortalProvider'
import { Skeleton } from './ui'

const scheduledLabel: Record<HomeScheduledState, string> = {
  success: '成功',
  failed: '失败',
  no_new_data: '无新数据',
  unknown: '未知',
}

function Scheduled({ settings }: { settings: HomeBackupSettings }) {
  const result = settings.scheduled
  if (result === undefined) return <p>暂时无法查询定时备份</p>
  if (!result) return <p>尚未收到定时备份结果</p>
  const success = result.last_success_at && formatDateTime(result.last_success_at)
  const checked = result.observed_at && formatDateTime(result.observed_at)
  return (
    <>
      <p>
        最近一次：{scheduledLabel[result.state] ?? '未知'}
        {result.state === 'success' && success ? ' · ' + success : checked && ' · 检查于 ' + checked}
      </p>
      {result.state !== 'success' && success && <p>上次定时备份成功 {success}</p>}
      {result.state === 'no_new_data' && <p>本次没有新数据，上次成功时间不变。</p>}
      {result.state === 'unknown' && <p>暂未确认结果，请稍后再查看。</p>}
      {result.platform_daily === undefined && mode(settings) === 'manual' && (
        <p>自动备份当前关闭，历史备份仍然保留。</p>
      )}
    </>
  )
}

function ManualRecord({ item }: { item: HomeBackupTask }) {
  const completed = item.completed_at && formatDateTime(item.completed_at)
  const snapshot = item.source_snapshot_at && formatDateTime(item.source_snapshot_at)
  return (
    <li>
      <span>{item.status === 'READY' ? '已完成' : '失败'}</span>
      <span>{completed || '提交于 ' + formatDateTime(item.created_at)}</span>
      {snapshot && snapshot !== completed && <small>快照 {snapshot}</small>}
    </li>
  )
}

type LastSuccess = HomeBackupSettings['last_success_at']

function ManualSummary({ last }: { last: LastSuccess }) {
  return <p>{last ? '上次手动备份成功 ' + formatDateTime(last) : '暂无手动备份记录'}</p>
}

function ManualHistory({ records, last }: { records: HomeBackupTask[]; last: LastSuccess }) {
  const [expanded, setExpanded] = useState(false)
  const items = records.filter(
    (item) => item.trigger !== 'scheduled' && ['READY', 'FAILED'].includes(item.status),
  )
  const visible = expanded ? items : items.slice(0, 5)
  if (!visible.length) return <ManualSummary last={last} />
  return (
    <>
      {last && !visible.some((item) => item.status === 'READY' && item.completed_at === last) && (
        <ManualSummary last={last} />
      )}
      <ul className="backup-log" aria-label="手动备份记录">
        {visible.map((item) => (
          <ManualRecord key={item.backup_id} item={item} />
        ))}
      </ul>
      {items.length > 5 && (
        <button
          type="button"
          className="btn btn-small btn-ghost"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? '收起' : '展开全部 ' + items.length + ' 条'}
        </button>
      )}
    </>
  )
}

function RecentBackups({ last }: { last: LastSuccess }) {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id ?? ''
  const history = useAsync(() => loadHistory(api, owner), [api], owner, { clearOnError: true })
  if (history.error)
    return (
      <p role="alert">
        暂时无法读取备份记录。
        <button type="button" className="btn btn-small btn-ghost" onClick={history.reload}>
          重试
        </button>
      </p>
    )
  if (!history.data) return <Skeleton lines={2} />
  return <ManualHistory records={history.data.items} last={last} />
}

interface Props {
  settings: HomeBackupSettings
  records?: HomeBackupTask[]
  latest?: HomeBackupTask | null
}

export function BackupHistory({ settings, records, latest }: Props) {
  const { api } = usePortal()
  const [open, setOpen] = useState(false)
  const last = settings.last_success_at
  const finished = latest && ['READY', 'FAILED'].includes(latest.status) ? latest.backup_id : ''
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>备份记录</summary>
      <div className="backup-scheduled">
        <h3>定时备份结果</h3>
        <Scheduled settings={settings} />
      </div>
      <h3>手动备份</h3>
      {!open ? null : !records && !api.getMyHomeBackupStatus ? (
        <ManualSummary last={last} />
      ) : records ? (
        <ManualHistory records={records} last={last} />
      ) : (
        <RecentBackups key={finished} last={last} />
      )}
    </details>
  )
}
