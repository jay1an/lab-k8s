import { useState } from 'react'
import { ApiError } from '../../api'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { GrantTable } from '../../components/tables'
import { Alert, ErrorState, Field, Modal, PageHeader, Section, Skeleton } from '../../components/ui'
import type { Grant, GrantState } from '../../api/types'
import { copy } from '../../i18n/zh'
import { refreshPortalData } from '../../lib/refresh'

const FILTERS: Array<{ label: string; value: GrantState | 'ALL' }> = [
  { label: copy.common.all, value: 'ALL' },
  { label: '生效中', value: 'ACTIVE' },
  { label: '待生效', value: 'SCHEDULED' },
  { label: '已撤销', value: 'REVOKED' },
  { label: '已过期', value: 'EXPIRED' },
]

export function AdminGrantsPage() {
  const { api } = usePortal()
  const [filter, setFilter] = useState<GrantState | 'ALL'>('ACTIVE')
  const state = useAsync(
    () => api.adminListGrants({ state: filter === 'ALL' ? undefined : [filter], limit: 100 }),
    [api, filter],
  )
  const users = useAsync(() => api.adminListUsers({ limit: 100 }), [api])
  const [selected, setSelected] = useState<Grant | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const nameFor = (subjectId: string): string => {
    const match = users.data?.items.find((user) => user.subject.coder_user_id === subjectId)
    return match?.subject.username ?? subjectId.slice(0, 8)
  }

  const revoke = async () => {
    if (!selected) return
    setBusy(true)
    setError(null)
    try {
      if (!reason.trim()) throw new ApiError({ status: 400, code: 'VALIDATION_FAILED', message: 'reason required' })
      await api.revokeGrant(selected.id, reason.trim(), crypto.randomUUID())
      refreshPortalData()
      setNotice(copy.admin.revokedNotice(`${selected.id.slice(0, 8)}…`))
      setSelected(null)
      setReason('')
      state.reload()
    } catch (error) {
      setError(error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        title={copy.admin.grantsTitle}
        description={copy.admin.grantsDesc}
        actions={
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              state.reload()
              users.reload()
            }}
          >
            {copy.common.refresh}
          </button>
        }
      />

      {notice ? (
        <Alert tone="success" title="授权已更新">
          {notice}
        </Alert>
      ) : null}

      <div className="filter-row" role="group" aria-label="按状态筛选授权">
        {FILTERS.map((item) => (
          <button
            key={item.value}
            type="button"
            className={`chip${filter === item.value ? ' chip-active' : ''}`}
            aria-pressed={filter === item.value}
            onClick={() => setFilter(item.value)}
          >
            {item.label}
          </button>
        ))}
      </div>

      <Section title={copy.admin.grantsSection} description={copy.admin.grantsSectionDesc}>
        {state.loading ? <Skeleton lines={5} /> : null}
        {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
        {state.data ? (
          <GrantTable
            items={state.data.items}
            empty={filter === 'ALL' ? '没有授权。' : `没有${FILTERS.find((item) => item.value === filter)?.label ?? ''}的授权。`}
            extraColumn={{ header: copy.admin.colMember, render: (grant) => <span className="mono">@{nameFor(grant.subject_id)}</span> }}
            actions={(grant) =>
              grant.state === 'ACTIVE' || grant.state === 'SCHEDULED' ? (
                <button
                  type="button"
                  className="btn btn-small btn-danger"
                  onClick={() => {
                    setSelected(grant)
                    setReason('')
                    setError(null)
                  }}
                >
                  {copy.admin.revoke}
                </button>
              ) : null
            }
          />
        ) : null}
      </Section>

      {selected ? (
        <Modal
          title={copy.admin.revokeTitle}
          description={`成员 @${nameFor(selected.subject_id)} · ${selected.spec.pool}`}
          onClose={() => setSelected(null)}
          footer={
            <>
              <button type="button" className="btn btn-ghost" onClick={() => setSelected(null)} disabled={busy}>
                {copy.common.cancel}
              </button>
              <button type="button" className="btn btn-danger" onClick={revoke} disabled={busy}>
                {busy ? copy.admin.revoking : copy.admin.revokeSubmit}
              </button>
            </>
          }
        >
          <Field label={copy.admin.revokeReason} required hint={copy.admin.revokeReasonHint}>
            <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          <Alert tone="info" title={copy.admin.revokeInfoTitle}>
            {copy.admin.revokeInfoBody}
          </Alert>
          {error ? <ErrorState error={error} compact /> : null}
        </Modal>
      ) : null}
    </>
  )
}
