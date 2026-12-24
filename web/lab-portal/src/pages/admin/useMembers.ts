import { useState } from 'react'
import { useAsync } from '../../hooks/useAsync'
import type { CreatedMember, MemberDirectory } from '../../api/members'
import { usePortal } from '../../portal/PortalProvider'

export function useMembers(reload: () => void) {
  const { api, me } = usePortal()
  const directory = useAsync<MemberDirectory | null>(
    async () => api.adminMembers ? api.adminMembers() : null,
    [api, me?.subject.coder_user_id], me?.subject.coder_user_id)
  const [dialog, setDialog] = useState<CreatedMember | 'new' | null>(null)
  const [notice, setNotice] = useState('')
  const data = directory.data?.enabled && !directory.error ? directory.data : null

  function refresh() {
    directory.reload()
    reload()
  }

  const dialogProps = dialog && {
    target: dialog === 'new' ? undefined : dialog,
    profiles: directory.data?.profiles ?? [],
    close: () => setDialog(null),
    complete: (message: string) => {
      setNotice(message)
      setDialog(null)
      refresh()
    },
    refresh,
  }
  return { refresh, data, open: setDialog, dialogProps, notice, error: directory.error }
}
