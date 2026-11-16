import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { clearPreviewMode, createPortalApi, readPortalEnv, type PortalEnv } from '../api'
import type { PortalApi } from '../api'
import { ApiError } from '../api/client'
import type { Me } from '../api/types'
import { LoadingPage } from '../components/ui'

interface PortalContextValue {
  api: PortalApi
  env: PortalEnv
  me: Me | null
  loading: boolean
  error: unknown
  reload: () => void
  logoutLocal: () => void
  sessionExpired: boolean
}

const PortalContext = createContext<PortalContextValue | null>(null)

export function PortalProvider({ children }: { children: ReactNode }) {
  const env = useMemo(() => readPortalEnv(), [])
  const [api, setApi] = useState<PortalApi | null>(null)
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [nonce, setNonce] = useState(0)
  const [authExpired, setAuthExpired] = useState(false)
  const expiredRef = useRef(false)

  // 演示适配器按需导入；正式构建不会加载合成数据模块。
  useEffect(() => {
    let active = true
    createPortalApi(env)
      .then((client) => {
        if (active) setApi(client)
      })
      .catch((reason: unknown) => {
        if (!active) return
        setError(reason)
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [env])

  /** 任一接口返回 401，立即清空身份，后续页面随路由卸载并丢失旧缓存。 */
  const invalidate = useCallback(() => {
    expiredRef.current = true
    setAuthExpired(true)
    setMe(null)
  }, [])

  // 对页面暴露受保护的客户端：401 统一失效，403 由页面清空自身数据。
  const guardedApi = useMemo<PortalApi | null>(() => {
    if (!api) return null
    return new Proxy(api, {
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
  }, [api, invalidate])

  useEffect(() => {
    if (!api) return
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

  /** 退出时清空门户身份/CSRF/预览缓存，并通知同浏览器其他标签页。 */
  const logoutLocal = useCallback(() => {
    expiredRef.current = true
    setAuthExpired(true)
    setMe(null)
    setError(null)
    api?.setCsrfToken?.('')
    clearPreviewMode()
    try {
      localStorage.setItem('lab-portal.logout', String(Date.now()))
    } catch {
      // 忽略存储禁用
    }
    try {
      new BroadcastChannel('lab-portal-auth').postMessage({ type: 'logout' })
    } catch {
      // 不支持 BroadcastChannel 时依赖 storage 事件
    }
  }, [api])

  useEffect(() => {
    const onLogout = () => {
      expiredRef.current = true
      setAuthExpired(true)
      setMe(null)
    }
    let channel: BroadcastChannel | null = null
    try {
      channel = new BroadcastChannel('lab-portal-auth')
      channel.addEventListener('message', (event) => {
        if (event.data?.type === 'logout') onLogout()
      })
    } catch {
      channel = null
    }
    const onStorage = (event: StorageEvent) => {
      if (event.key === 'lab-portal.logout') onLogout()
    }
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload()
    }
    window.addEventListener('storage', onStorage)
    window.addEventListener('pageshow', onPageShow)
    return () => {
      channel?.close()
      window.removeEventListener('storage', onStorage)
      window.removeEventListener('pageshow', onPageShow)
    }
  }, [])

  const sessionExpired = authExpired || Boolean(me === null && error && (error as { status?: number }).status === 401)

  const value = useMemo<PortalContextValue>(
    () => ({ api: (guardedApi ?? api)!, env, me, loading, error, reload, logoutLocal, sessionExpired }),
    [guardedApi, api, env, me, loading, error, reload, logoutLocal, sessionExpired],
  )

  if (!api || !guardedApi) return <LoadingPage label="正在初始化门户…" />

  return <PortalContext.Provider value={value}>{children}</PortalContext.Provider>
}

export function usePortal(): PortalContextValue {
  const context = useContext(PortalContext)
  if (!context) throw new Error('usePortal must be used inside PortalProvider')
  return context
}
