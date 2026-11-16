import { useState } from 'react'
import type { ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { tierLabel } from '../lib/format'
import type { Persona } from '../api/fixtures'
import type { ResourceScenario } from '../api/resources-fixtures'
import { copy } from '../i18n/zh'
import { environmentLabel, IS_IDENTITY, IS_REVIEW } from '../lib/environment'
import { endSessionHref, loadIdentityRuntimeConfig, LogoutError } from '../lib/identityConfig'
import { coderCsrfToken, oidcLoginHref } from '../lib/session'

interface NavItem {
  to: string
  label: string
  end?: boolean
}

const memberNav: NavItem[] = [
  { to: '/', label: copy.nav.overview, end: true },
  { to: '/resources', label: copy.nav.resources },
  { to: '/workspaces', label: copy.nav.workspaces },
  { to: '/requests', label: copy.nav.requests },
  { to: '/grants', label: copy.nav.grants },
  { to: '/storage', label: copy.nav.storage },
]

const adminNav: NavItem[] = [
  { to: '/admin/approvals', label: copy.nav.approvals },
  { to: '/admin/users', label: copy.nav.users },
  { to: '/admin/grants', label: copy.nav.adminGrants },
  { to: '/admin/audit', label: copy.nav.audit },
]

const personaZh: Record<Persona, string> = {
  basic: '基础成员',
  gpu: 'GPU 成员',
  advanced: '全池成员',
  admin: '平台管理员（基础等级）',
  onboarding: '新成员（Home 未配置）',
}

const scenarioZh: Record<ResourceScenario, string> = {
  fresh: copy.preview.scenarioFresh,
  degraded: copy.preview.scenarioDegraded,
  unknown: copy.preview.scenarioUnknown,
  unsafe: copy.preview.scenarioUnsafe,
  expired: copy.preview.scenarioExpired,
  'expired-failing': copy.preview.scenarioExpiredFailing,
  failing: copy.preview.scenarioFailing,
  session: copy.preview.scenarioSession,
  stopped: copy.preview.scenarioStopped,
}

function NavSection({ title, items }: { title: string; items: NavItem[] }) {
  return (
    <div className="nav-section">
      <p className="nav-title">{title}</p>
      <nav aria-label={title}>
        {items.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `nav-link${isActive ? ' nav-link-active' : ''}`}
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

export function AppShell({ children }: { children?: ReactNode }) {
  const { me, env, logoutLocal } = usePortal()
  const location = useLocation()
  const isAdmin = Boolean(me?.subject.is_admin)
  const title = routeTitle(location.pathname)
  const [loggingOut, setLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState<LogoutError | null>(null)

  async function handleLogout() {
    if (loggingOut) return
    setLoggingOut(true)
    setLogoutError(null)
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
      // 官方 logout 只撤销当前浏览器会话；401 表示会话已经失效，可继续 IdP 退出。
      if (status !== 200 && status !== 401) throw new LogoutError('coder', `Coder 返回 HTTP ${status}`)

      const config = await loadIdentityRuntimeConfig()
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

      logoutLocal()
      window.location.assign(endSessionHref(config))
    } catch (reason) {
      setLogoutError(reason instanceof LogoutError ? reason : new LogoutError('config', '退出配置或请求失败'))
      setLoggingOut(false)
    }
  }

  if (logoutError) {
    const detail =
      logoutError.stage === 'coder'
        ? copy.app.logoutCoderStage
        : logoutError.stage === 'idp'
          ? copy.app.logoutIdpStage
          : copy.app.logoutConfigStage
    return (
      <div className="standalone">
        <div className="standalone-card">
          <h1>{copy.app.logoutErrorTitle}</h1>
          <p>{detail}</p>
          <p className="muted small">{logoutError.message}</p>
          <div className="logout-actions">
            <button className="btn btn-primary" type="button" onClick={handleLogout}>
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

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            实
          </span>
          <span>
            <strong>{copy.app.name}</strong>
            <span className="brand-sub">{copy.app.pilot}</span>
          </span>
        </div>

        <NavSection title={copy.nav.member} items={memberNav} />
        {isAdmin ? <NavSection title={copy.nav.admin} items={adminNav} /> : null}

        <div className="nav-section">
          <p className="nav-title">{copy.nav.coder}</p>
          <a className="nav-link nav-link-external" href="/workspaces">
            {copy.nav.coderWorkspaces} <span aria-hidden="true">↗</span>
          </a>
          <a className="nav-link nav-link-external" href="/templates">
            {copy.nav.templates} <span aria-hidden="true">↗</span>
          </a>
          <p className="nav-hint">{copy.nav.coderHint}</p>
        </div>

        <div className="sidebar-footer">
          {me ? (
            <div className="identity-chip">
              <span className="avatar" aria-hidden="true">
                {initials(me.subject.display_name ?? me.subject.username)}
              </span>
              <span className="identity-text">
                <strong>{me.subject.display_name ?? me.subject.username}</strong>
                <span className="muted small">
                  {tierLabel(me.subject.tier)}
                  {me.subject.is_admin ? ' · 平台管理员' : ''}
                </span>
              </span>
            </div>
          ) : null}
          {me ? (
            <button className="btn btn-secondary logout-button" type="button" onClick={handleLogout} disabled={loggingOut}>
              {loggingOut ? copy.app.loggingOut : copy.app.logout}
            </button>
          ) : null}
          <p className="sidebar-meta">
            {copy.app.version}
            <br />
            {env.mode === 'fixture' ? copy.app.disconnected : copy.app.connected}
            <br />
            {environmentLabel()} · {title}
          </p>
        </div>
      </aside>

      <main className="main">
        {IS_IDENTITY ? (
          <div className="preview-banner" role="status">
            <strong>{copy.app.identityBannerTitle}</strong> {copy.app.identityBannerBody}
          </div>
        ) : null}
        {IS_REVIEW ? (
          <div className="preview-banner" role="status">
            <strong>{copy.app.reviewBannerTitle}</strong> {copy.app.reviewBannerBody}
          </div>
        ) : null}
        {env.mode === 'fixture' ? (
          <div className="preview-banner" role="status">
            <strong>{copy.app.previewTitle}</strong>{' '}
            <span>
              {copy.app.previewBody} {copy.app.persona}：
              <strong>{personaZh[(env.persona ?? 'basic') as Persona]}</strong>
              {env.scenario !== 'fresh' ? (
                <>
                  {' '}
                  · {copy.app.scenario}：<strong>{scenarioZh[env.scenario]}</strong>
                </>
              ) : null}
            </span>
          </div>
        ) : null}
        <div className="main-inner">{children ?? <Outlet />}</div>
      </main>
    </div>
  )
}

function initials(name: string): string {
  const parts = name.split(/[\s._-]+/).filter(Boolean)
  if (parts.length === 1) return (parts[0] ?? '?').slice(0, 1).toUpperCase()
  return (parts[0]?.[0] ?? '?').toUpperCase() + (parts[1]?.[0]?.toUpperCase() ?? '')
}

function routeTitle(pathname: string): string {
  if (pathname.startsWith('/admin/approvals')) return copy.nav.approvals
  if (pathname.startsWith('/admin/users')) return copy.nav.users
  if (pathname.startsWith('/admin/grants')) return copy.nav.adminGrants
  if (pathname.startsWith('/admin/audit')) return copy.nav.audit
  if (pathname.startsWith('/admin')) return copy.nav.admin
  if (pathname.startsWith('/resources')) return copy.nav.resources
  if (pathname.startsWith('/workspaces')) return copy.nav.workspaces
  if (pathname.startsWith('/requests')) return copy.nav.requests
  if (pathname.startsWith('/grants')) return copy.nav.grants
  if (pathname.startsWith('/storage')) return copy.nav.storage
  return copy.nav.overview
}
