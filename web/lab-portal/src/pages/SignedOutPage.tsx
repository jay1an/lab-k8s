import { copy } from '../i18n/zh'
import { IS_IDENTITY } from '../lib/environment'
import { oidcLoginHref } from '../lib/session'

/** 官方 IdP end-session 回跳页；不自动发起 SSO，只给主动重新登录入口。 */
export function SignedOutPage() {
  return (
    <div className="standalone">
      {IS_IDENTITY ? (
        <div className="preview-banner" role="status">
          <strong>{copy.app.identityBannerTitle}</strong> {copy.app.identityBannerBody}
        </div>
      ) : null}
      <div className="standalone-card">
        <h1>{copy.app.signedOutTitle}</h1>
        <p>{copy.app.signedOutBody}</p>
        <a className="btn btn-primary" href={oidcLoginHref('/lab/')}>
          {copy.app.signedOutLogin}
        </a>
      </div>
    </div>
  )
}
