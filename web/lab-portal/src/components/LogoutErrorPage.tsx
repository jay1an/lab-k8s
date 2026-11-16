import { copy } from '../i18n/zh'
import { oidcLoginHref } from '../lib/session'
import type { LogoutStage } from '../lib/identityConfig'

export function LogoutErrorPage({
  stage,
  message,
  onRetry,
}: {
  stage?: LogoutStage
  message?: string
  onRetry: () => void
}) {
  const detail =
    stage === 'coder' ? copy.app.logoutCoderStage : stage === 'idp' ? copy.app.logoutIdpStage : copy.app.logoutConfigStage
  return (
    <div className="standalone">
      <div className="standalone-card">
        <h1>{copy.app.logoutErrorTitle}</h1>
        <p>{detail}</p>
        {message ? <p className="muted small">{message}</p> : null}
        <div className="logout-actions">
          <button className="btn btn-primary" type="button" onClick={onRetry}>
            {copy.app.logoutRetry}
          </button>
          <a className="btn btn-secondary" href={oidcLoginHref()}>
            {copy.app.logoutSignIn}
          </a>
        </div>
      </div>
    </div>
  )
}
