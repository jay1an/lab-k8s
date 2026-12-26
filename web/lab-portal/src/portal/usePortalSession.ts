import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { PortalApi } from '../api'
import { ApiError } from '../api/transport'
import type { Me } from '../api/types'
import { PORTAL_REFRESH_EVENT, ProfileReady } from '../lib/refresh'
import { clearTrainingEntry } from '../lib/trainingEntry'
import { pollVisible, setupInterval, setupStage } from '../lib/visibleRefresh'

interface Session {
  me: Me | null
  error: unknown
  loading: boolean
  sessionExpired: boolean
}

const opening: Session = { me: null, error: null, loading: true, sessionExpired: false }

function clearLogoutMarker() {
  try {
    sessionStorage.removeItem('lab-portal.logout')
    sessionStorage.removeItem('lab-portal.logout.state')
  } catch {
    // A normal session works without browser storage.
  }
}

/**
 * Login is a full-page navigation. Once this tab has confirmed logout or
 * expiry, no poll, focus event or pending response may resume the session.
 * A read after an acknowledged write supersedes all earlier /me reads.
 */
export function usePortalSession(client: PortalApi | null) {
  const [session, setSession] = useState<Session>(opening)
  const latest = useRef<symbol>()
  const closed = useRef(false)
  const owner = useRef<string>()
  const invalidate = useCallback(() => {
    if (closed.current) return
    closed.current = true
    latest.current = undefined
    owner.current = undefined
    client?.setCsrfToken?.('')
    clearTrainingEntry()
    setSession({ me: null, error: null, sessionExpired: true, loading: false })
  }, [client])

  // Individual endpoints can legitimately deny a particular operation.
  // Only authentication failure ends the entire session here.
  const api = useMemo(
    () =>
      client &&
      new Proxy(client, {
        get(target, property, receiver) {
          const fn = Reflect.get(target, property, receiver)
          if (typeof fn !== 'function') return fn
          return (...args: unknown[]) => {
            const caller = owner.current
            const result = Reflect.apply(fn, target, args)
            if (!(result instanceof Promise)) return result
            return result.catch((error: unknown) => {
              if (caller === owner.current && error instanceof ApiError && error.status === 401) invalidate()
              throw error
            })
          }
        },
      }),
    [client, invalidate],
  )

  const read = useCallback(
    async (setup: boolean) => {
      // A background setup check must not supersede a manual refresh in flight.
      if (!client || closed.current || (setup && latest.current)) return
      const request = Symbol()
      latest.current = request
      if (!owner.current) setSession(opening)
      try {
        const me = await client.getMe()
        if (request !== latest.current) return
        if (setup && owner.current !== me.subject.coder_user_id) return invalidate()
        owner.current = me.subject.coder_user_id
        client.setCsrfToken?.(me.csrf_token)
        clearLogoutMarker()
        setSession({ me, error: null, sessionExpired: false, loading: false })
        if (setup && !setupStage(me)) window.dispatchEvent(new ProfileReady())
      } catch (error) {
        if (request !== latest.current) return
        if (error instanceof ApiError) {
          if (error.status === 401) return invalidate()
          // On /me itself a denial or an identity conflict invalidates the
          // previous profile. Preserve the response for the recovery screen.
          if (error.status === 403 || error.status === 409) {
            owner.current = undefined
            client.setCsrfToken?.('')
            clearTrainingEntry()
            setSession({ me: null, error, loading: false, sessionExpired: false })
            return
          }
        }
        // Keep a known user's forms mounted if the network is temporarily down.
        setSession((previous) => ({ ...previous, error, loading: false }))
      } finally {
        if (request === latest.current) latest.current = undefined
      }
    },
    [client, invalidate],
  )

  const reload = useCallback(() => read(false), [read])
  useEffect(() => {
    if (!client) return
    void reload()
    const refresh = (event: Event) => {
      if (!(event instanceof ProfileReady)) void reload()
    }
    window.addEventListener(PORTAL_REFRESH_EVENT, refresh)
    return () => {
      latest.current = undefined
      window.removeEventListener(PORTAL_REFRESH_EVENT, refresh)
    }
  }, [client, reload])

  const setup = setupStage(session.me)
  useEffect(() => {
    if (!setup) return
    return pollVisible(
      () => read(true),
      (attempts) => setupInterval(setup, attempts),
    )
  }, [setup, read])

  return { ...session, api, reload, invalidate }
}
