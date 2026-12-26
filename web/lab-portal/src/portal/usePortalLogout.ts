import { useCallback, useEffect, useRef, useState } from 'react'
import { clearPreviewMode } from '../api'
import { endSessionHref, loadIdentityRuntimeConfig, LogoutError, type LogoutStage } from '../lib/identityConfig'
import { coderCsrfToken } from '../lib/session'

export type LogoutState =
  | { status: 'idle' | 'pending' }
  | { status: 'error'; stage: LogoutStage; message: string }

async function timed<T>(ms: number, action: (signal: AbortSignal) => Promise<T>) {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), ms)
  try {
    return await action(controller.signal)
  } finally {
    window.clearTimeout(timeout)
  }
}

async function logoutCoder(signal: AbortSignal) {
  let status: number
  try {
    const csrf = await coderCsrfToken(signal)
    const response = await fetch('/api/v2/users/logout', {
      method: 'POST',
      signal,
      redirect: 'error',
      credentials: 'same-origin',
      headers: { Accept: 'application/json', 'X-CSRF-TOKEN': csrf },
    })
    status = response.status
  } catch {
    throw new LogoutError('coder', '无法连接 Coder 或缺少 CSRF token')
  }
  if (status !== 200 && status !== 401) throw new LogoutError('coder', `Coder 返回 HTTP ${status}`)
}

async function logoutIdentityProvider() {
  const config = await timed(8000, loadIdentityRuntimeConfig)
  const state = crypto.randomUUID()
  try {
    sessionStorage.setItem('lab-portal.logout', 'pending')
    sessionStorage.setItem('lab-portal.logout.state', state)
  } catch {
    throw new LogoutError('config', '无法记录本次退出状态')
  }
  try {
    await timed(5000, (signal) =>
      fetch(config.issuer + '/.well-known/openid-configuration', {
        mode: 'no-cors',
        cache: 'no-store',
        credentials: 'omit',
        signal,
      }),
    )
    window.location.assign(endSessionHref(config, state))
  } catch {
    throw new LogoutError('idp', '身份服务不可达')
  }
}

export function usePortalLogout(invalidate: () => void) {
  const channelRef = useRef<BroadcastChannel | null>(null)
  const busy = useRef(false)
  const coderEnded = useRef(false)
  const [logoutState, setLogoutState] = useState<LogoutState>({ status: 'idle' })

  const logoutLocal = useCallback(() => {
    invalidate()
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
  }, [invalidate])

  useEffect(() => {
    const onLogout = invalidate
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
  }, [invalidate])

  const startLogout = useCallback(async () => {
    if (busy.current) return
    busy.current = true
    setLogoutState({ status: 'pending' })
    try {
      // Once Coder confirms logout, the browser may no longer be able
      // to read its CSRF meta. Retry only the unfinished IdP step.
      if (!coderEnded.current) {
        await timed(12000, logoutCoder)
        coderEnded.current = true
        logoutLocal()
      }
      await logoutIdentityProvider()
    } catch (reason) {
      busy.current = false
      setLogoutState({
        status: 'error',
        stage: reason instanceof LogoutError ? reason.stage : 'config',
        message: reason instanceof Error ? reason.message : '退出失败',
      })
    }
  }, [logoutLocal])

  return { logoutState, logoutLocal, startLogout }
}
