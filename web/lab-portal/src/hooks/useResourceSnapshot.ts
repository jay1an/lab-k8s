import { useCallback, useEffect, useRef, useState } from 'react'
import type { ResourceSnapshot } from '../api/resources-types'
import { usePortal } from '../portal/PortalProvider'

interface SnapshotState {
  data: ResourceSnapshot | null
  error: unknown
  loading: boolean
  refreshing: boolean
  lastSuccessAt: number | null
  reload: () => void
}

/**
 * 资源快照的适中轮询：保留上次成功数据，失败时不清空、不假装新鲜；
 * 卸载或账号变化时取消进行中的请求，避免复用上一个账号的缓存。
 */
export function useResourceSnapshot(pollMs = 60_000): SnapshotState {
  const { api, me } = usePortal()
  const [data, setData] = useState<ResourceSnapshot | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [lastSuccessAt, setLastSuccessAt] = useState<number | null>(null)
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
        setError(reason)
      } finally {
        if (current === generation.current) {
          setLoading(false)
          setRefreshing(false)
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
    void load(true)
    const timer = window.setInterval(() => void load(false), pollMs)
    return () => {
      generation.current += 1
      window.clearInterval(timer)
    }
  }, [load, meId, pollMs])

  return { data, error, loading, refreshing, lastSuccessAt, reload: () => void load(false) }
}
