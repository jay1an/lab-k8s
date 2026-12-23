import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { clearPreviewMode, createPortalApi, readPortalEnv, type PortalEnv } from '../api'
import { coderCsrfToken } from '../lib/session'
import { clearTrainingEntry } from '../lib/trainingEntry'
import { PORTAL_REFRESH_EVENT, refreshPortalData } from '../lib/refresh'
import { pollVisible, setupInterval, setupStage } from '../lib/visibleRefresh'
import { endSessionHref, loadIdentityRuntimeConfig, LogoutError, type LogoutStage } from '../lib/identityConfig'
import type { PortalApi } from '../api'
import { ApiError } from '../api/client'
import type { Me } from '../api/types'
import { LoadingPage } from '../components/ui'
import { useWorkspaceReleases } from '../hooks/useWorkspaceReleases'

interface PortalContextValue {
  api: PortalApi
  env: PortalEnv
  me: Me | null
  loading: boolean
  error: unknown
  reload: () => void
  noteStop: (id: string) => void
  releasing?: string[]
  logoutLocal: () => void
  startLogout: () => void
  logoutState: { status: 'idle' | 'pending' | 'error'; stage?: LogoutStage; message?: string }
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
  const [logoutState, setLogoutState] = useState<{ status: 'idle' | 'pending' | 'error'; stage?: LogoutStage; message?: string }>({ status: 'idle' })
  const expiredRef = useRef(false)
  const generationRef = useRef(0)
  const meRef = useRef<Me | null>(null)

  useEffect(() => {
    meRef.current = me
  }, [me])
  const channelRef = useRef<BroadcastChannel | null>(null)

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
    clearTrainingEntry()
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
    const generation = generationRef.current
    // 首次加载/身份失效才显示全页 Loading；写操作后的后台重取不卸载路由，
    // 以保留未保存表单输入。
    const initial = meRef.current === null
    if (initial) setLoading(true)
    else setLoading(false)
    setError(null)
    api
      .getMe()
      .then((session) => {
        if (!active || generation !== generationRef.current) return
        if (expiredRef.current) {
          expiredRef.current = false
          setAuthExpired(false)
        }
        api.setCsrfToken?.(session.csrf_token)
        setMe(session)
        setLogoutState({ status: 'idle' })
        try {
          sessionStorage.removeItem('lab-portal.logout')
          sessionStorage.removeItem('lab-portal.logout.state')
        } catch {
          // 忽略
        }
      })
      .catch((reason: unknown) => {
        if (!active || generation !== generationRef.current) return
        if (reason instanceof ApiError && reason.status === 401) {
          setAuthExpired(true)
          setMe(null)
        }
        setError(reason)
      })
      .finally(() => {
        if (active && generation === generationRef.current && initial) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [api, nonce])

  useEffect(() => {
    const refresh = () => setNonce((value) => value + 1)
    window.addEventListener(PORTAL_REFRESH_EVENT, refresh)
    return () => window.removeEventListener(PORTAL_REFRESH_EVENT, refresh)
  }, [])

  // Follow the first enrollment and Home initialization without dropping the
  // current screen on a transient read failure. Only one poll owns /me.
  const setup = setupStage(me)
  useEffect(() => {
    if (!api || !me || !setup) return
    const userId = me.subject.coder_user_id
    const pollGeneration = generationRef.current
    let active = true
    const current = () => active && pollGeneration === generationRef.current && !expiredRef.current
    const stop = pollVisible(async () => {
      if (!current()) return
      try {
        const session = await api.getMe()
        if (!current()) return
        if (session.subject.coder_user_id !== userId) return invalidate()
        api.setCsrfToken?.(session.csrf_token)
        setMe(session)
        if (!setupStage(session)) refreshPortalData()
      } catch (reason) {
        if (!current()) return
        if (reason instanceof ApiError && (reason.status === 401 || reason.status === 403)) invalidate()
      }
    }, attempts => setupInterval(setup, attempts))
    return () => {
      active = false
      stop()
    }
  }, [api, me?.subject.coder_user_id, setup, invalidate, nonce])

  const reload = useCallback(() => {
    generationRef.current += 1
    expiredRef.current = false
    setAuthExpired(false)
    setLogoutState({ status: 'idle' })
    setNonce((value) => value + 1)
  }, [])

  /** 退出时清空门户身份/CSRF/预览缓存，并通知同浏览器其他标签页。 */
  const logoutLocal = useCallback(() => {
    clearTrainingEntry()
    generationRef.current += 1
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
      channelRef.current?.postMessage({ type: 'logout' })
    } catch {
      // 不支持 BroadcastChannel 时依赖 storage 事件
    }
  }, [api])

  useEffect(() => {
    const onLogout = () => {
      clearTrainingEntry()
      generationRef.current += 1
      expiredRef.current = true
      setAuthExpired(true)
      setMe(null)
    }
    try {
      channelRef.current = new BroadcastChannel('lab-portal-auth')
      channelRef.current.addEventListener('message', (event) => {
        if (event.data?.type === 'logout') onLogout()
      })
    } catch {
      channelRef.current = null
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
      channelRef.current?.close()
      channelRef.current = null
      window.removeEventListener('storage', onStorage)
      window.removeEventListener('pageshow', onPageShow)
    }
  }, [])

  const startLogout = useCallback(() => {
    if (logoutState.status === 'pending') return
    setLogoutState({ status: 'pending' })
    ;(async () => {
      try {
        let status: number
        try {
          const csrf = await coderCsrfToken()
          const response = await fetch('/api/v2/users/logout', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { Accept: 'application/json', 'X-CSRF-TOKEN': csrf },
          })
          status = response.status
        } catch {
          throw new LogoutError('coder', '无法连接 Coder 或缺少 CSRF token')
        }
        if (status !== 200 && status !== 401) throw new LogoutError('coder', `Coder 返回 HTTP ${status}`)

        // 官方 Coder 会话一旦确认注销，立即失效本地身份并通知其他标签页；
        // 后续配置/IdP 失败也不能回填旧敏感视图。
        logoutLocal()

        const config = await loadIdentityRuntimeConfig()
        const state = crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`
        try {
          sessionStorage.setItem('lab-portal.logout', 'pending')
          sessionStorage.setItem('lab-portal.logout.state', state)
        } catch {
          throw new LogoutError('config', '无法记录本次退出状态')
        }
        try {
          const controller = new AbortController()
          const timer = setTimeout(() => controller.abort(), 5000)
          await fetch(`${config.issuer}/.well-known/openid-configuration`, {
            mode: 'no-cors',
            cache: 'no-store',
            credentials: 'omit',
            signal: controller.signal,
          }).finally(() => clearTimeout(timer))
        } catch {
          throw new LogoutError('idp', '身份服务不可达')
        }
        window.location.assign(endSessionHref(config, state))
      } catch (reason) {
        setLogoutState({
          status: 'error',
          stage: reason instanceof LogoutError ? reason.stage : 'config',
          message: reason instanceof Error ? reason.message : '退出失败',
        })
      }
    })()
  }, [logoutLocal, logoutState.status])

  const sessionExpired = authExpired || Boolean(me === null && error && (error as { status?: number }).status === 401)

  const refreshBudget = useCallback(() => setNonce(value => value + 1), [])
  const { noteStop, releasing } = useWorkspaceReleases(guardedApi, me, refreshBudget)
  const value = useMemo<PortalContextValue>(
    () => ({ api: (guardedApi ?? api)!, env, me, loading, error, reload, logoutLocal, startLogout, logoutState, sessionExpired, noteStop, releasing }),
    [guardedApi, api, env, me, loading, error, reload, logoutLocal, startLogout, logoutState, sessionExpired, noteStop, releasing],
  )

  if (!api || !guardedApi) return <LoadingPage label="正在初始化门户…" />

  return <PortalContext.Provider value={value}>{children}</PortalContext.Provider>
}

export function usePortal(): PortalContextValue {
  const context = useContext(PortalContext)
  if (!context) throw new Error('usePortal must be used inside PortalProvider')
  return context
}
