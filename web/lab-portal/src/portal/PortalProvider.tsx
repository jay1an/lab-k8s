import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { createPortalApi, readPortalEnv, type PortalEnv } from '../api'
import type { PortalApi } from '../api'
import { ApiError } from '../api/client'
import type { Me } from '../api/types'

interface PortalContextValue {
  api: PortalApi
  env: PortalEnv
  me: Me | null
  loading: boolean
  error: unknown
  reload: () => void
  sessionExpired: boolean
}

const PortalContext = createContext<PortalContextValue | null>(null)

export function PortalProvider({ children }: { children: ReactNode }) {
  const env = useMemo(() => readPortalEnv(), [])
  const api = useMemo(() => createPortalApi(env), [env])
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [nonce, setNonce] = useState(0)
  const [authExpired, setAuthExpired] = useState(false)
  const expiredRef = useRef(false)

  /** 任一接口返回 401，立即清空身份，后续页面随路由卸载并丢失旧缓存。 */
  const invalidate = useCallback(() => {
    expiredRef.current = true
    setAuthExpired(true)
    setMe(null)
  }, [])

  // 对页面暴露受保护的客户端：401 统一失效，403 由页面清空自身数据。
  const guardedApi = useMemo<PortalApi>(() => {
    const proxy = new Proxy(api, {
      get(target, property, receiver) {
        const value = Reflect.get(target, property, receiver)
        if (typeof value !== 'function') return value
        return (...args: unknown[]) => {
          const result = (value as (...input: unknown[]) => unknown).apply(target, args)
          if (!(result instanceof Promise)) return result
          return result.catch((reason: unknown) => {
            if (reason instanceof ApiError && reason.status === 401) invalidate()
            throw reason
          })
        }
      },
    })
    return proxy
  }, [api, invalidate])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    api
      .getMe()
      .then((session) => {
        if (!active) return
        if (expiredRef.current) {
          expiredRef.current = false
          setAuthExpired(false)
        }
        api.setCsrfToken?.(session.csrf_token)
        setMe(session)
      })
      .catch((reason: unknown) => {
        if (!active) return
        if (reason instanceof ApiError && reason.status === 401) {
          setAuthExpired(true)
          setMe(null)
        }
        setError(reason)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [api, nonce])

  const reload = useCallback(() => {
    expiredRef.current = false
    setAuthExpired(false)
    setNonce((value) => value + 1)
  }, [])

  const sessionExpired = authExpired || Boolean(me === null && error && (error as { status?: number }).status === 401)

  const value = useMemo<PortalContextValue>(
    () => ({ api: guardedApi, env, me, loading, error, reload, sessionExpired }),
    [guardedApi, env, me, loading, error, reload, sessionExpired],
  )

  return <PortalContext.Provider value={value}>{children}</PortalContext.Provider>
}

export function usePortal(): PortalContextValue {
  const context = useContext(PortalContext)
  if (!context) throw new Error('usePortal must be used inside PortalProvider')
  return context
}
