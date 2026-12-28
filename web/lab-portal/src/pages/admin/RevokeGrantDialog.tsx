import { useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import type { Grant } from '../../api/types'
import { grantSummary } from '../../components/GrantActivity'
import { Alert, ErrorState, Field, Modal } from '../../components/ui'
import { copy } from '../../i18n/zh'
import { textLimit } from '../../lib/applications'
import { formatDateTime } from '../../lib/format'
import { usePortal } from '../../portal/PortalProvider'

const labels = copy.admin

export function canRevoke(grant: Grant) {
  if (grant.revoked_at || grant.state === 'REVOKED') return false
  // Shared grants can back a job even when the last use has been consumed.
  if (grant.active_training_id) return true
  return ['ACTIVE', 'SCHEDULED'].includes(grant.state) && Date.parse(grant.valid_until) > Date.now()
}

function stillMatches(original: Grant, current?: Grant) {
  return (
    current &&
    canRevoke(current) &&
    original.id === current.id &&
    original.subject_id === current.subject_id &&
    original.state === current.state &&
    original.active_training_id === current.active_training_id &&
    original.uses_consumed === current.uses_consumed &&
    original.spec.gpu_scope === current.spec.gpu_scope &&
    original.run_deadline === current.run_deadline &&
    original.valid_until === current.valid_until
  )
}

type Props = {
  original: Grant
  current?: Grant
  loading: boolean
  member: string
  onClose: () => void
  onReload: () => void
  onRevoked: (grant: Grant) => void
}

export function RevokeGrantDialog({ original, current, loading, member, onClose, onReload, onRevoked }: Props) {
  const { api } = usePortal()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const lock = useRef(false)
  const retry = useRef<{ reason: string; key: string }>()
  const note = textLimit(reason)
  const value = reason.trim()
  const job = original.active_training_id
  const trainingOnly = original.spec.gpu_scope === 'training'
  const conflict = error instanceof ApiError && error.status === 409
  const changed = conflict || !stillMatches(original, current)
  const blocked = busy || loading || changed || !value || note.excess > 0
  const timeLabel = original.run_deadline ? '最迟结束' : trainingOnly ? '最迟开始' : '原到期时间'

  async function revoke() {
    if (blocked || lock.current) return
    lock.current = true
    setBusy(true)
    setError(null)
    try {
      if (retry.current?.reason !== value) retry.current = { reason: value, key: crypto.randomUUID() }
      const result = await api.revokeGrant(original.id, value, retry.current.key, job)
      if (result.id !== original.id || result.subject_id !== original.subject_id || result.state !== 'REVOKED') {
        throw new Error('未确认撤销结果')
      }
      onRevoked(result)
    } catch (failure) {
      setError(failure)
      onReload()
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return (
    <Modal
      title={labels.revokeTitle}
      description={member + ' · ' + grantSummary(original)}
      onClose={() => {
        if (!lock.current) onClose()
      }}
      dismissDisabled={busy}
      footer={
        <>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={onClose}>
            {copy.common.cancel}
          </button>
          <button type="button" className="btn btn-danger" disabled={blocked} onClick={revoke}>
            {busy ? labels.revoking : job ? '停止训练并撤销' : labels.revokeSubmit}
          </button>
        </>
      }
    >
      {!changed && (
        <p className="grant-review-time">
          {timeLabel}　{formatDateTime(original.run_deadline ?? original.valid_until)}
        </p>
      )}
      {changed ? (
        <Alert
          tone="warning"
          title={
            current?.active_training_id
              ? '授权状态已变更，已有训练在使用。请返回列表核对。'
              : '授权状态已变更，请返回列表核对。'
          }
        />
      ) : job ? (
        <Alert tone="warning" title="撤销后，这次训练将停止。" />
      ) : (
        <p>
          {trainingOnly
            ? '撤销后，这次授权不能再用于训练。'
            : '正在运行的工作区不受影响。下次启动时会重新检查额度。'}
        </p>
      )}
      <Field label={labels.revokeReason} required hint={note.hint}>
        <textarea
          rows={3}
          aria-invalid={note.excess > 0}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          disabled={busy || changed}
        />
      </Field>
      {error && !conflict ? <ErrorState error={error} compact /> : null}
    </Modal>
  )
}
