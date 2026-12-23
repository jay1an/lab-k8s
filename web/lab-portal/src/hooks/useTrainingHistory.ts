import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { isRunningJob, type TrainingHistory } from '../api/training'
import { PORTAL_REFRESH_EVENT } from '../lib/refresh'
import { usePortal } from '../portal/PortalProvider'

type Page = TrainingHistory & { owner: string; expanded: boolean }

// Only the newest page needs periodic refreshes. Older jobs are terminal.
// If a full page of newer jobs arrived while away, start a fresh page instead
// of silently skipping the gap between the new and old results.
function merge(owner: string, previous: Page | undefined, page: TrainingHistory, append: boolean): Page {
  if (previous?.owner === owner) {
    const ids = new Set(page.items.map(j => j.id))
    if (append) return {
      owner, expanded: true, next_cursor: page.next_cursor,
      items: [...previous.items.filter(j => !ids.has(j.id)), ...page.items],
    }
    if (previous.expanded && page.next_cursor && previous.items.some(j => ids.has(j.id))) {
      const items = [...page.items, ...previous.items.filter(j => !ids.has(j.id))]
      return { ...previous, items }
    }
  }
  return { ...page, owner, expanded: false }
}

export function useTrainingHistory() {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id
  const [page, setPage] = useState<Page>()
  const [error, setError] = useState<unknown>()
  const [loading, setLoading] = useState(true)
  const [more, setMore] = useState(false)
  const generation = useRef(0)
  const busy = useRef(false)
  const data = owner && page?.owner === owner ? page : null

  const load = useCallback(async (cursor?: string) => {
    if (!owner || !api.listTrainingJobs || busy.current) return
    busy.current = true
    const current = ++generation.current
    setLoading(true)
    setMore(!!cursor)
    try {
      const result = await api.listTrainingJobs({ limit: 20, ...(cursor ? { cursor } : {}) })
      if (current !== generation.current) return
      if (cursor && cursor === result.next_cursor) throw new Error('无法读取更早的任务')
      setPage(prev => merge(owner, prev, result, !!cursor))
      setError(undefined)
    } catch (e) {
      if (current !== generation.current) return
      if (e instanceof ApiError && [401, 403].includes(e.status)) setPage(undefined)
      setError(e)
    } finally {
      if (current === generation.current) {
        busy.current = false
        setLoading(false)
        setMore(false)
      }
    }
  }, [api, owner])

  const reload = useCallback(() => { void load() }, [load])
  useEffect(() => {
    setPage(undefined)
    setError(undefined)
    reload()
    window.addEventListener(PORTAL_REFRESH_EVENT, reload)
    return () => {
      generation.current++
      busy.current = false
      window.removeEventListener(PORTAL_REFRESH_EVENT, reload)
    }
  }, [reload])

  const active = data?.items.some(isRunningJob)
  useEffect(() => {
    const tick = () => { if (document.visibilityState === 'visible') reload() }
    const timer = window.setInterval(tick, active && !error ? 4000 : 30000)
    document.addEventListener('visibilitychange', tick)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [active, error, reload])

  const cursor = data?.next_cursor
  return { data, loading, more, error, reload, loadMore: cursor ? () => void load(cursor) : null }
}
