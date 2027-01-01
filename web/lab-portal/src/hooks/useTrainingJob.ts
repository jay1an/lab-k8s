import { useCallback, useEffect, useRef, useState } from 'react'
import { canCancelJob, isRunningJob, lostTrainingAccess, trainingStatus, type TrainingJob } from '../api/training'
import { usePortal } from '../portal/PortalProvider'
import { useTrackJob } from '../portal/TrainingProgress'
import { useAsync } from './useAsync'
import { useVisiblePoll } from './useVisiblePoll'

function verified(job: TrainingJob, id: string) {
  return job?.id === id && typeof job.status === 'string' && Object.hasOwn(trainingStatus, job.status)
}

// A pre-cancel GET can arrive after the POST. A terminal result always wins,
// and retirement can never go backwards to a cancellable phase.
function current(observed: TrainingJob | null, accepted: TrainingJob | null) {
  if (!observed || !accepted || accepted.id !== observed.id || !isRunningJob(observed)) return observed
  return canCancelJob(observed) || !isRunningJob(accepted) ? accepted : observed
}

// TrainingRecords mounts a separate detail for each task, within one owner.
export function useTrainingJob(id: string) {
  const { api } = usePortal()
  const item = useAsync(
    async () => {
      const value = await api.getTrainingJob!(id)
      if (!verified(value, id)) throw Error('任务记录不匹配')
      return value
    },
    [api, id],
    id,
  )
  const key = useRef<string>()
  const [accepted, setAccepted] = useState<TrainingJob | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const denied = lostTrainingAccess(item.error) ? item.error : lostTrainingAccess(error) ? error : null
  const job = denied ? null : current(item.data, accepted)
  const active = !!job && isRunningJob(job)
  const canCancel = !!job && canCancelJob(job)
  useTrackJob(job, denied || item.error, id)
  useEffect(() => {
    if (canCancel) return
    // Remember a final or stopping status from another client too.
    setAccepted(job)
    setConfirm(false)
  }, [job, canCancel])
  // A finished run can become the source of a continuation in another tab.
  // Recheck it while visible, and restore file actions after the child exits.
  const refreshSource = job?.can_resume || job?.file_state === 'in_use'
  // Capacity comes from the detail response. While waiting for hardware
  // there is no live training log, so avoid polling at the running rate.
  const interval = job?.status === 'queued' ? 10_000 : active ? 2400 : refreshSource ? 30_000 : 0
  useVisiblePoll(item.reload, denied ? 0 : item.error ? 10_000 : interval, item.loading)

  const close = useCallback(() => {
    if (!saving) setConfirm(false)
  }, [saving])

  function open() {
    if (!canCancel || saving) return
    setError(null)
    setConfirm(true)
  }

  async function cancel() {
    if (!canCancel || !confirm || saving) return
    setSaving(true)
    setError(null)
    try {
      key.current ??= crypto.randomUUID()
      const response = await api.cancelTraining!(id, key.current)
      if (!verified(response, id) || canCancelJob(response)) throw Error('未能确认取消结果')
      setAccepted(response)
      setConfirm(false)
      item.reload()
    } catch (cause) {
      setError(cause)
      // An interrupted response may hide a successful cancellation. Recheck
      // before offering another click, without automatically repeating a POST.
      if (!lostTrainingAccess(cause)) item.reload()
    } finally {
      setSaving(false)
    }
  }

  return {
    item,
    job,
    denied,
    active,
    canCancel,
    open,
    close,
    cancel,
    confirm: confirm && canCancel,
    error,
    saving: saving || (!!error && item.loading),
  }
}
