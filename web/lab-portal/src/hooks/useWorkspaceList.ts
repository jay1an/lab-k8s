import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { listSnapshots, matchedSnapshot, watchWorkspaceChange } from '../api/coderWorkspaces'
import type { Snapshot } from '../api/coderWorkspaces'
import type { WorkspaceSummary } from '../api/resources-types'
import { usePortal } from '../portal/PortalProvider'
import { PORTAL_REFRESH_EVENT } from '../lib/refresh'

const pageSize = 20

export function isAuthFailure(reason: unknown) {
  return reason instanceof ApiError && (reason.status === 401 || reason.status === 403)
}

export function workRank(ws: WorkspaceSummary) {
  return ws.status === 'running' ? 0 : ws.status === 'starting' || ws.status === 'stopping' ? 1 : ws.status === 'failed' ? 2 : 3
}

export function useWorkspaceList(focusId = '', creating = false) {
  const { api, me, reload } = usePortal()
  const id = me?.subject.coder_user_id ?? ''
  const [data, setData] = useState<{ owner: string; items: WorkspaceSummary[]; snapshots: Map<string, Snapshot>; next: string | null }>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [more, setMore] = useState(false)
  const [waiting, setWaiting] = useState<{ id: string; started: number; previous?: string }>()
  const [hint, setHint] = useState('')
  const initial = useRef(creating ? focusId : '')
  const pages = useRef(1)
  const generation = useRef(0)

  const load = useCallback(async (append?: string) => {
    const current = ++generation.current
    if (!id) return
    setMore(!!append)
    setLoading(true)
    try {
      // Fetch Policy first for visibility. Missing optional Coder details never replaces its results.
      const hints = listSnapshots(api, id).catch(() => new Map<string, Snapshot>())
      const items = new Map<string, WorkspaceSummary>()
      let cursor: string | null = append ?? null
      const count = append ? 1 : pages.current
      for (let page = 0; page < count; page++) {
        const result = await api.listMyWorkspaces({ limit: pageSize, ...(cursor ? { cursor } : {}) })
        if (generation.current !== current) return
        for (const row of result.items) {
          if (row.owner_id === id && row.status !== 'deleted') items.set(row.id, row)
        }
        cursor = result.next_cursor
        if (!cursor) break
      }
      const snapshots = await hints
      if (generation.current !== current) return
      if (append) pages.current++
      setError(null)
      setData(prev => {
        const unique = new Map((append && prev?.owner === id ? prev.items : []).map(row => [row.id, row]))
        items.forEach((row, key) => unique.set(key, row))
        return { owner: id, items: Array.from(unique.values()), next: cursor, snapshots }
      })
    } catch (e) {
      if (generation.current !== current) return
      if (isAuthFailure(e)) setData(undefined)
      setError(e)
    } finally {
      if (generation.current === current) {
        setMore(false)
        setLoading(false)
      }
    }
  }, [api, id])

  useEffect(() => {
    pages.current = 1
    setWaiting(initial.current ? { id: initial.current, started: Date.now() } : undefined)
    setData(undefined)
    setError(null)
    void load()
    return () => { generation.current++ }
  }, [load])

  const list = data?.owner === id ? data : null
  const entries = list?.snapshots
  const items = (list?.items ?? []).map(row => ({ row, snapshot: matchedSnapshot(row, entries) }))
    .sort((a, b) => Number(b.row.id === focusId) - Number(a.row.id === focusId) ||
      workRank(a.row) - workRank(b.row) || (b.snapshot?.lastUsed ?? 0) - (a.snapshot?.lastUsed ?? 0))
  const moving = items.some(({ row }) => workRank(row) === 1 || row.status === 'deleting' ||
    (row.status === 'running' && row.agent_status === 'connecting'))
  const tracked = waiting && items.find(i => i.row.id === waiting.id)
  const accepted = tracked && tracked.snapshot && tracked.snapshot.build !== waiting?.previous
  const unsettled = waiting && (!accepted || tracked?.row.status === 'unknown' ||
    (tracked?.row.status === 'running' && tracked.row.agent_status !== 'connected'))
  const frequency = moving || unsettled ? 2500 : 30000
  // Refresh the budget once, after both sources see the new build finish.
  const completed = !!(accepted && tracked && !unsettled && !error &&
    ['running', 'stopped', 'failed'].includes(tracked.row.status))
  useEffect(() => {
    if (!completed) return
    setWaiting(undefined)
    reload()
  }, [completed, reload])
  // One visible, in-flight action at most. Never subscribe using an ID
  // from the query string alone, or when the owner's list is stale.
  const watched = !error && tracked && (unsettled || workRank(tracked.row) === 1) ? tracked.row.id : ''
  useEffect(() => {
    if (!watched) return
    let close: (() => void) | undefined
    const sync = () => {
      close?.()
      close = document.visibilityState === 'visible'
        ? watchWorkspaceChange(api, id, watched, () => setHint(watched))
        : undefined
    }
    sync()
    document.addEventListener('visibilitychange', sync)
    return () => {
      document.removeEventListener('visibilitychange', sync)
      close?.()
    }
  }, [api, id, watched])

  useEffect(() => {
    if (!hint || loading) return
    setHint('')
    if (hint === watched && document.visibilityState === 'visible') void load()
  }, [hint, watched, loading, load])

  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === 'visible' && !loading) void load()
    }
    const timer = window.setInterval(refresh, frequency)
    window.addEventListener(PORTAL_REFRESH_EVENT, refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      clearInterval(timer)
      window.removeEventListener(PORTAL_REFRESH_EVENT, refresh)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [frequency, load, loading])

  useEffect(() => {
    if (!waiting) return
    const timer = window.setTimeout(() => setWaiting(undefined), Math.max(0, waiting.started + 90000 - Date.now()))
    return () => clearTimeout(timer)
  }, [waiting])

  return {
    loading, error, items, more, waiting: accepted || (waiting && Date.now() - waiting.started > 12000) ? undefined : waiting?.id,
    loadMore: list?.next ? () => void load(list.next!) : null,
    refresh: () => void load(),
    changed: (id: string) => {
      setWaiting({ id, started: Date.now(), previous: entries?.get(id)?.build })
      void load()
    },
  }
}
