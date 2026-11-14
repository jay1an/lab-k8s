import { useCallback, useEffect, useRef, useState } from 'react'
import type { ResourceSnapshot } from '../api/resources-types'
import { ApiError } from '../api/client'
import { usePortal } from '../portal/PortalProvider'

interface SnapshotState {
  data: ResourceSnapshot | null
  error: unknown
  loading: boolean
  refreshing: boolean
  lastSuccessAt: number | null
  /** 本地时钟，用于判断来源是否已过 fresh_until；后台回前台也会更新。 */
  now: number
  reload: () => void
}

/**
 * 资源快照轮询：保留上次成功数据，但新鲜度由本地时间与来源的
 * observed_at/fresh_until 决定；401/403 立即清空，避免跨账号复用。
 */
export function useResourceSnapshot(pollMs = 60_000): SnapshotState {
  const { api, me } = usePortal()
  const [data, setData] = useState<ResourceSnapshot | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [lastSuccessAt, setLastSuccessAt] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const generation = useRef(0)
  const meId = me?.subject.coder_user_id ?? null

  const load = useCallback(
    async (initial: boolean) => {
      const current = ++generation.current
      if (initial) setLoading(true)
      else setRefreshing(true)
      try {
        const snapshot = await api.getResourceSnapshot()
        if (current !== generation.current) return
        setData(snapshot)
        setError(null)
        setLastSuccessAt(Date.now())
      } catch (reason) {
        if (current !== generation.current) return
        if (reason instanceof ApiError && (reason.status === 401 || reason.status === 403)) {
          setData(null)
          setLastSuccessAt(null)
        }
        setError(reason)
      } finally {
        if (current === generation.current) {
          setLoading(false)
          setRefreshing(false)
          setNow(Date.now())
        }
      }
    },
    [api],
  )

  useEffect(() => {
    if (!meId) return
    generation.current += 1
    setData(null)
    setError(null)
    setLastSuccessAt(null)
    setNow(Date.now())
    void load(true)
    const timer = window.setInterval(() => void load(false), pollMs)
    const tick = window.setInterval(() => setNow(Date.now()), 10_000)
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        setNow(Date.now())
        void load(false)
      }
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      generation.current += 1
      window.clearInterval(timer)
      window.clearInterval(tick)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [load, meId, pollMs])

  return { data, error, loading, refreshing, lastSuccessAt, now, reload: () => void load(false) }
}
