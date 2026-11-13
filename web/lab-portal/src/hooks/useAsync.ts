import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | null
  error: unknown
  loading: boolean
  reload: () => void
}

/**
 * Small async-state hook with stale-response protection. The portal avoids a
 * data-fetching dependency: every page needs loading, error and retry anyway.
 */
export function useAsync<T>(loader: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [loading, setLoading] = useState(true)
  const [nonce, setNonce] = useState(0)
  const generation = useRef(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader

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
  }, [...deps, nonce])

  const reload = useCallback(() => setNonce((value) => value + 1), [])
  return { data, error, loading, reload }
}
