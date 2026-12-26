import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { createPortalApi, readPortalEnv, type PortalApi, type PortalEnv } from '../api'
import type { Me } from '../api/types'
import { ErrorState, LoadingPage } from '../components/ui'
import { useWorkspaceReleases } from '../hooks/useWorkspaceReleases'
import { usePortalLogout, type LogoutState } from './usePortalLogout'
import { usePortalSession } from './usePortalSession'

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
  logoutState: LogoutState
  sessionExpired: boolean
}

const PortalContext = createContext<PortalContextValue | null>(null)

export function PortalProvider({ children }: { children: ReactNode }) {
  const env = useMemo(() => readPortalEnv(), [])
  const [client, setClient] = useState<PortalApi | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [failure, setFailure] = useState<{ error: unknown }>()

  useEffect(() => {
    let active = true
    createPortalApi(env).then(
      (value) => {
        if (active) setClient(value)
      },
      (error) => {
        if (active) setFailure({ error })
      },
    )
    return () => {
      active = false
    }
  }, [env, attempt])

  const { api, me, loading, error, reload, sessionExpired, invalidate } = usePortalSession(client)
  const { logoutLocal, startLogout, logoutState } = usePortalLogout(invalidate)
  const { noteStop, releasing } = useWorkspaceReleases(api, me, reload)
  const value = useMemo<PortalContextValue | null>(
    () =>
      api && {
        api,
        env,
        me,
        loading,
        error,
        reload,
        logoutLocal,
        startLogout,
        logoutState,
        sessionExpired,
        noteStop,
        releasing,
      },
    [
      api,
      env,
      me,
      loading,
      error,
      reload,
      logoutLocal,
      startLogout,
      logoutState,
      sessionExpired,
      noteStop,
      releasing,
    ],
  )

  if (failure)
    return (
      <div className="standalone">
        <div className="standalone-card">
          <ErrorState
            error={failure.error}
            onRetry={() => {
              setFailure(undefined)
              setAttempt((n) => n + 1)
            }}
          />
        </div>
      </div>
    )
  if (!value) return <LoadingPage label="正在初始化门户…" />
  return <PortalContext.Provider value={value}>{children}</PortalContext.Provider>
}

export function usePortal(): PortalContextValue {
  const context = useContext(PortalContext)
  if (!context) throw new Error('usePortal must be used inside PortalProvider')
  return context
}
