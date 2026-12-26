import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { PORTAL_REFRESH_EVENT } from '../lib/refresh'

export interface AsyncState<T> {
  data: T | null
  error: unknown
  loading: boolean
  reload: () => void
}

/**
 * 异步状态：401/403 表示身份或权限已失效，必须清除旧数据，不能继续展示
 * 旧账号的入口；普通的 5xx/网络错误保留历史数据并显示错误。
 * resetKey 变化时也会清空。权限入口指定 clearOnError，避免重试期间恢复旧链接。
 */
export function useAsync<T>(
  loader: () => Promise<T>,
  deps: unknown[],
  resetKey?: string,
  { clearOnError = false }: { clearOnError?: boolean } = {},
): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [nonce, setNonce] = useState(0)
  const generation = useRef(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader
  const resetRef = useRef(resetKey)

  useEffect(() => {
    if (resetRef.current === resetKey) return
    resetRef.current = resetKey
    generation.current += 1
    setData(null)
    setError(null)
  }, [resetKey])

  useEffect(() => {
    const current = ++generation.current
    let active = true
    setLoading(true)
    setError(null)
    loaderRef
      .current()
      .then((value) => {
        if (!active || current !== generation.current) return
        setData(value)
      })
      .catch((reason: unknown) => {
        if (!active || current !== generation.current) return
        if (clearOnError || (reason instanceof ApiError && (reason.status === 401 || reason.status === 403))) {
          setData(null)
        }
        setError(reason)
      })
      .finally(() => {
        if (!active || current !== generation.current) return
        setLoading(false)
      })
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, resetKey, nonce, clearOnError])

  useEffect(() => {
    const refresh = () => setNonce((value) => value + 1)
    window.addEventListener(PORTAL_REFRESH_EVENT, refresh)
    return () => window.removeEventListener(PORTAL_REFRESH_EVENT, refresh)
  }, [])

  const reload = useCallback(() => setNonce((value) => value + 1), [])
  if (resetRef.current !== resetKey) return { data: null, error: null, loading: true, reload }
  return { data, error, loading, reload }
}
