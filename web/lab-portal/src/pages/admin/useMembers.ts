import { useEffect, useRef, useState } from 'react'
import { useAsync } from '../../hooks/useAsync'
import type { CreatedMember, MemberDirectory } from '../../api/members'
import { usePortal } from '../../portal/PortalProvider'

type Dialog = { kind: 'account'; target?: CreatedMember } | { kind: 'name'; target: CreatedMember }

export function useMembers(reload: () => void) {
  const { api, me } = usePortal()
  const directory = useAsync<MemberDirectory | null>(
    async () => (api.adminMembers ? api.adminMembers() : null),
    [api, me?.subject.coder_user_id],
    me?.subject.coder_user_id,
  )
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [notice, setNotice] = useState('')
  const data = directory.data?.enabled && !directory.error ? directory.data : null

  // Keep the list and member status in sync across login and graduation,
  // without resetting the quota editor on every poll.
  const prior = useRef<string>()
  const revision = data?.services?.students
    .map((p) =>
      [
        p.id,
        p.coder_user_id,
        p.revision,
        p.retirement,
        p.busy,
        p.storage_busy,
        p.activity?.training,
        p.activity?.gpu_held,
        p.activity?.workspace,
      ].join('/'),
    )
    .sort()
    .join(',')
  useEffect(() => {
    if (revision !== undefined && prior.current !== undefined && revision !== prior.current) reload()
    prior.current = revision
  }, [revision, reload])

  const tracking = data?.services?.students.some(
    (plan) =>
      plan.storage_busy ||
      plan.busy ||
      ['checking', 'retiring', 'queued', 'disk', 'retry', 'cloud', 'teacher', 'portal'].includes(plan.stage),
  )
  useEffect(() => {
    if (!tracking || dialog) return
    function check() {
      if (document.visibilityState === 'visible') directory.reload()
    }
    const timer = setInterval(check, 12000)
    document.addEventListener('visibilitychange', check)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', check)
    }
  }, [tracking, dialog, directory.reload])

  function refresh() {
    directory.reload()
    reload()
  }

  function open(target: CreatedMember | 'new') {
    setDialog({ kind: 'account', target: target === 'new' ? undefined : target })
  }
  function editName(target: CreatedMember) {
    setDialog({ kind: 'name', target })
  }

  const actions = {
    close: () => setDialog(null),
    complete: (message: string) => {
      setNotice(message)
      setDialog(null)
      refresh()
    },
    refresh,
  }
  const dialogProps = dialog?.kind === 'account' && {
    ...actions,
    target: dialog.target,
    profiles: directory.data?.profiles ?? [],
    services: directory.data?.services,
  }
  const nameProps = dialog?.kind === 'name' && { ...actions, target: dialog.target }
  const initial = directory.loading && !directory.data && !!api.adminMembers
  return { refresh, data, open, editName, dialogProps, nameProps, notice, initial, error: directory.error }
}
