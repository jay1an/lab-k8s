import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { copy } from '../i18n/zh'
import { LoadingPage } from '../components/ui'
import { usePortal } from '../portal/PortalProvider'
import { IS_IDENTITY } from '../lib/environment'
import { oidcLoginHref } from '../lib/session'

const MARKER = 'lab-portal.logout'
const STATE = 'lab-portal.logout.state'

/** 仅在本次 IdP 确认回跳且实际会话已失效时显示“已退出登录”。 */
export function SignedOutPage() {
  const { me, loading, error, sessionExpired, reload, env } = usePortal()
  const location = useLocation()
  const [marker, setMarker] = useState<string | null>(() => {
    try {
      return sessionStorage.getItem(MARKER)
    } catch {
      return null
    }
  })
  const params = new URLSearchParams(location.search)
  const returnedState = params.get('state')
  const expectedState = (() => {
    try {
      return sessionStorage.getItem(STATE)
    } catch {
      return null
    }
  })()
  const status = (error as { status?: number } | null)?.status
  const unauthenticated = Boolean(sessionExpired || status === 401)
  const unknown = !loading && !me && !unauthenticated
  const confirmed =
    !loading &&
    !me &&
    unauthenticated &&
    Boolean(returnedState && expectedState && returnedState === expectedState)

  useEffect(() => {
    if (!confirmed) return
    try {
      sessionStorage.setItem(MARKER, 'complete')
      sessionStorage.removeItem(STATE)
    } catch {
      // 忽略存储禁用
    }
    setMarker('complete')
  }, [confirmed])

  if (loading) return <LoadingPage label="正在确认登录状态…" />

  const banner = IS_IDENTITY ? (
    <div className="preview-banner" role="status">
      <strong>{copy.app.identityBannerTitle}</strong> {copy.app.identityBannerBody}
    </div>
  ) : null

  if (unknown) {
    return (
      <div className="standalone">
        {env?.mode === 'fixture' ? (
          <div className="preview-banner" role="status">
            演示模式：合成数据，未连接后台
          </div>
        ) : null}
        {banner}
        <div className="standalone-card">
          <h1>{copy.app.signedOutUnknownTitle}</h1>
          <p>{copy.app.signedOutUnknownBody}</p>
          {status ? <p className="muted small">HTTP {status}</p> : null}
          <div className="logout-actions">
            <button className="btn btn-primary" type="button" onClick={reload}>
              {copy.app.signedOutRetry}
            </button>
            <a className="btn btn-secondary" href="/lab/">
              {copy.app.signedOutBack}
            </a>
          </div>
        </div>
      </div>
    )
  }

  if (me) {
    return (
      <div className="standalone">
        {env?.mode === 'fixture' ? (
          <div className="preview-banner" role="status">
            演示模式：合成数据，未连接后台
          </div>
        ) : null}
        {banner}
        <div className="standalone-card">
          <h1>{copy.app.signedOutActiveTitle}</h1>
          <p>{copy.app.signedOutActiveBody}</p>
          <div className="logout-actions">
            <a className="btn btn-primary" href="/lab/">
              {copy.app.signedOutBack}
            </a>
          </div>
        </div>
      </div>
    )
  }

  // 只有确认 401（未登录）时，本次回跳 state 或完成标记才可表示完整退出。
  const complete = unauthenticated && (confirmed || marker === 'complete')
  return (
    <div className="standalone">
      {banner}
      <div className="standalone-card">
        <h1>{complete ? copy.app.signedOutTitle : copy.app.signedOutUnconfirmedTitle}</h1>
        <p>{complete ? copy.app.signedOutBody : copy.app.signedOutUnconfirmedBody}</p>
        <div className="logout-actions">
          <a className="btn btn-primary" href={oidcLoginHref('/lab/')}>
            {copy.app.signedOutLogin}
          </a>
          {!complete ? (
            <a className="btn btn-secondary" href="/lab/">
              {copy.app.signedOutBack}
            </a>
          ) : null}
        </div>
      </div>
    </div>
  )
}
