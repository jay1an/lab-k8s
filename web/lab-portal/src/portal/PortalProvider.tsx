import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { createPortalApi, readPortalEnv, type PortalEnv } from '../api'
import type { PortalApi } from '../api'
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

  useEffect(() => {
    let active = true
    setLoading(true)
    setError(null)
    api
      .getMe()
      .then((session) => {
        if (!active) return
        api.setCsrfToken?.(session.csrf_token)
        setMe(session)
      })
      .catch((reason: unknown) => {
        if (!active) return
        setError(reason)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [api, nonce])

  const reload = useCallback(() => setNonce((value) => value + 1), [])
  const sessionExpired = Boolean(me === null && error && (error as { status?: number }).status === 401)

  const value = useMemo<PortalContextValue>(
    () => ({ api, env, me, loading, error, reload, sessionExpired }),
    [api, env, me, loading, error, reload, sessionExpired],
  )

  return <PortalContext.Provider value={value}>{children}</PortalContext.Provider>
}

export function usePortal(): PortalContextValue {
  const context = useContext(PortalContext)
  if (!context) throw new Error('usePortal must be used inside PortalProvider')
  return context
}
