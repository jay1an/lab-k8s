import { hasReadyHome } from '../lib/homeDisk'
import { useEffect, useRef, useState } from 'react'
import { ApiError, type PortalApi } from '../api/client'
import type { HomeBackupFrequency, HomeBackupTask, HomeBackupSettings } from '../api/home-backup'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'
import { useVisiblePoll } from './useVisiblePoll'

const inProgress = new Set(['PENDING', 'LEASED', 'RUNNING'])

function sameOwner(owner: string, value?: string) {
  if (!owner || (value !== undefined && value !== owner)) throw new Error('个人盘归属已变化，请刷新页面')
}

function checkTask(owner: string, task: HomeBackupTask) {
  sameOwner(owner, task.owner_id)
  if (
    !task.backup_id ||
    !(inProgress.has(task.status) || task.status === 'READY' || task.status === 'FAILED')
  ) {
    throw new Error('无法确认备份状态')
  }
}

export async function loadHistory(api: PortalApi, owner: string) {
  if (!api.getMyHomeBackupStatus) throw new Error('暂时无法读取备份记录')
  const history = await api.getMyHomeBackupStatus()
  for (const task of history.items) checkTask(owner, task)
  return history
}

async function overview(api: PortalApi, owner: string) {
  if (!api.getMyHomeBackupSettings) return null
  const settings = await api.getMyHomeBackupSettings()
  sameOwner(owner, settings.owner_id)

  // Current Policy returns both task fields from one ordered list. An explicit null means idle.
  // Older installations omit these fields. Never race the two endpoints.
  const legacy =
    settings.active === undefined || settings.latest === undefined ? await loadHistory(api, owner) : undefined
  const { active, latest } = legacy ?? settings
  if (active === undefined || latest === undefined) throw new Error('缺少备份状态')
  if (latest) checkTask(owner, latest)
  if (active) {
    checkTask(owner, active)
    if (!inProgress.has(active.status)) throw new Error('备份状态不一致')
  }
  const running = active ?? (latest && inProgress.has(latest.status) ? latest : null)
  return { settings, running, latest, records: legacy?.items }
}

export function mode(settings: HomeBackupSettings): HomeBackupFrequency {
  return settings.enabled ? settings.frequency : 'manual'
}

// Read back mutations from the same endpoint that supplied the page. A slow
// read must not re-enable "立即备份" or turn HTTP 202 into a successful backup.
export function useHomeBackup() {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id ?? ''
  const retry = useRef<{ previous: string | null; key: string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [submission, setSubmission] = useState<{ id: string; waiting: HomeBackupTask | null } | null>(null)
  const [saved, setSaved] = useState<HomeBackupFrequency | null>(null)
  const status = useAsync(() => overview(api, owner), [api], owner)
  const { data, loading } = status
  const latest = data?.latest
  const waiting = submission?.waiting
  const acknowledged =
    !!waiting &&
    (waiting.backup_id === latest?.backup_id ||
      waiting.backup_id === data?.running?.backup_id ||
      (!!latest?.created_at &&
        !!waiting.created_at &&
        Date.parse(latest.created_at) > Date.parse(waiting.created_at)))
  // The receipt only bridges the first read. Once observed, a later empty
  // snapshot (for example a replacement disk) must stay empty.
  useEffect(() => {
    if (waiting && acknowledged) setSubmission({ id: waiting.backup_id, waiting: null })
  }, [waiting, acknowledged])
  const active = data?.running ?? (acknowledged ? null : waiting)
  const unavailable =
    !api.getMyHomeBackupSettings ||
    (status.error instanceof ApiError && [404, 501].includes(status.error.status))
  // useAsync drops the snapshot on 401/403. An old POST receipt cannot
  // re-arm polling for a session that has since lost access.
  const polling = data && !unavailable && active ? (status.error ? 15000 : 5000) : 0
  useVisiblePoll(status.reload, polling, loading || busy)

  const homeReady = hasReadyHome(me?.home)
  const settings = data?.settings
  const targetUnavailable = settings?.target_configured === false || settings?.target_state === 'UNAVAILABLE'
  const canSubmit =
    homeReady &&
    !targetUnavailable &&
    !active &&
    !!settings &&
    !status.error &&
    !busy &&
    !loading &&
    !!api.requestMyHomeBackup

  async function mutate(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    setSaved(null)
    try {
      await action()
      status.reload()
      return true
    } catch (reason) {
      if (reason instanceof ApiError && reason.uncertainWrite) status.reload()
      setError(reason)
      return false
    } finally {
      setBusy(false)
    }
  }

  const backupNow = () => {
    if (!canSubmit) return
    return mutate(async () => {
      if (!api.requestMyHomeBackup) return
      // Never resend automatically. Retrying an ambiguous write against
      // the same inventory must request the original acknowledgement.
      const previous = latest?.backup_id ?? null
      const key = retry.current?.previous === previous ? retry.current.key : crypto.randomUUID()
      retry.current = undefined
      try {
        const task = await api.requestMyHomeBackup(key)
        checkTask(owner, task)
        setSubmission({ id: task.backup_id, waiting: task })
      } catch (reason) {
        if (reason instanceof ApiError && reason.uncertainWrite) retry.current = { previous, key }
        throw reason
      }
    })
  }

  const save = (frequency: HomeBackupFrequency) => {
    if (busy || loading || status.error || !settings || (targetUnavailable && frequency !== 'manual')) return
    return mutate(async () => {
      if (!api.updateMyHomeBackupSettings) return
      const result = await api.updateMyHomeBackupSettings(
        { enabled: frequency !== 'manual', frequency },
        crypto.randomUUID(),
      )
      sameOwner(owner, result.owner_id)
      setSaved(frequency)
    })
  }
  return {
    api,
    status,
    busy,
    active,
    saved,
    error,
    unavailable,
    homeReady,
    targetUnavailable,
    canSubmit,
    backupNow,
    save,
    completed: submission?.id === latest?.backup_id && latest?.status === 'READY',
  }
}
