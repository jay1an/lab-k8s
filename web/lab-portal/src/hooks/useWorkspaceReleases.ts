import { useCallback, useEffect, useState } from 'react'
import type { PortalApi } from '../api/client'
import type { Me, UsageView } from '../api/types'

interface Pending {
  owner: string
  ids: string[]
  goal: number
}

function charged(u?: UsageView) {
  const used = u?.usage?.workspaces
  const held = u?.reserved?.workspaces
  return used != null && held != null ? used + held : undefined
}

// A stopped Coder build can precede the actual removal of the pod and the
// accounting update. Only the server's usage response can change a balance.
// Track across page changes, including a jump to a new task immediately after stop.
export function useWorkspaceReleases(api: PortalApi | null, me: Me | null, refresh: () => void) {
  const [pending, setPending] = useState<Pending>()
  const owner = me?.subject.coder_user_id
  const count = charged(me?.usage)
  const noteStop = useCallback((id: string) => {
    if (!owner) return
    setPending(prev => {
      if (prev?.owner === owner && prev.ids.includes(id)) return prev
      const current = prev?.owner === owner ? prev : undefined
      return { owner, ids: [...(current?.ids ?? []), id], goal: Math.max(0, (current?.goal ?? count ?? 1) - 1) }
    })
  }, [owner, count])

  useEffect(() => {
    if (!pending) return
    if (!api || pending.owner !== owner || (count != null && count <= pending.goal)) {
      setPending(undefined)
      return
    }
    let live = true
    let last = count
    let timer: number
    const delays = [2500, 2500, 3500, 4500, 7000, 10000]
    const next = async () => {
      if (document.visibilityState === 'visible') {
        try {
          const balance = charged(await api.getMyUsage())
          if (!live) return
          if (balance != null && balance !== last) {
            last = balance
            refresh()
          }
        } catch {
          // Keep the last server values. A subsequent read or the normal poll can recover.
        }
      }
      if (!live) return
      if (!delays.length) setPending(undefined)
      else timer = window.setTimeout(next, delays.shift())
    }
    timer = window.setTimeout(next, delays.shift())
    return () => { live = false; clearTimeout(timer) }
  }, [pending, api, owner, count, refresh])
  return { noteStop, releasing: pending?.owner === owner ? pending?.ids : undefined }
}
