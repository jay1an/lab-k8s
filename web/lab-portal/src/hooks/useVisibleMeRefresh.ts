import { useEffect } from 'react'
import { pollVisible, setupStage } from '../lib/visibleRefresh'
import { usePortal } from '../portal/PortalProvider'

export function useVisibleMeRefresh(intervalMs = 60_000): void {
  const { me, reload } = usePortal()
  const setup = setupStage(me)
  const owner = me?.subject.coder_user_id
  useEffect(() => {
    // PortalProvider follows setup across routes. Do not also reload /me here.
    if (!owner || setup) return
    return pollVisible(reload, () => intervalMs)
  }, [owner, reload, intervalMs, setup])
}
