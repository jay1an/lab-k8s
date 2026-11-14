import type { ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { tierLabel } from '../lib/format'
import { personaLabel, type Persona } from '../api/fixtures'
import { Pill } from './ui'

interface NavItem {
  to: string
  label: string
  end?: boolean
}

const memberNav: NavItem[] = [
  { to: '/', label: 'Overview', end: true },
  { to: '/requests', label: 'My requests' },
  { to: '/grants', label: 'My grants' },
  { to: '/storage', label: 'Storage' },
]

const adminNav: NavItem[] = [
  { to: '/admin/approvals', label: 'Approvals' },
  { to: '/admin/users', label: 'Users & quotas' },
  { to: '/admin/grants', label: 'Grants' },
  { to: '/admin/audit', label: 'Audit log' },
]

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
  const { me, env } = usePortal()
  const location = useLocation()
  const isAdmin = Boolean(me?.subject.is_admin)
  const title = routeTitle(location.pathname)
  const reviewEnvironment = import.meta.env.VITE_REVIEW_PREVIEW === 'true'

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            LP
          </span>
          <span>
            <strong>Lab Portal</strong>
            <span className="brand-sub">Coder pilot</span>
          </span>
        </div>

        <NavSection title="Member" items={memberNav} />
        {isAdmin ? <NavSection title="Platform Admin" items={adminNav} /> : null}

        <div className="nav-section">
          <p className="nav-title">Coder</p>
          <a className="nav-link nav-link-external" href="/workspaces">
            Workspaces <span aria-hidden="true">↗</span>
          </a>
          <a className="nav-link nav-link-external" href="/templates">
            Templates <span aria-hidden="true">↗</span>
          </a>
          <p className="nav-hint">
            Terminal, SSH, VS Code and JupyterLab open from a workspace in Coder. The portal does not proxy those
            connections.
          </p>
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
                  {me.subject.is_admin ? ' · Platform Admin' : ''}
                </span>
              </span>
            </div>
          ) : null}
          <p className="sidebar-meta">
            Portal 0.1 · Public API v1.1
            <br />
            {env.mode === 'fixture' ? 'Fixture preview' : 'Live'} · {title}
          </p>
        </div>
      </aside>

      <main className="main">
        {env.mode === 'live' && reviewEnvironment ? (
          <div className="preview-banner" role="status">
            <strong>Review environment.</strong>{' '}
            Accounts and workspaces are simulated. Changes stay in this test environment.
          </div>
        ) : null}
        {env.mode === 'fixture' ? (
          <div className="preview-banner" role="status">
            <strong>Preview mode — synthetic data.</strong>{' '}
            <span>
              This build is not connected to the live Lab API. Actions only change this browser tab. Persona:{' '}
              <strong>{personaLabel((env.persona ?? 'basic') as Persona)}</strong>.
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
  return (parts[0]?.[0] ?? '?').toUpperCase() + (parts[1]?.[0]?.toUpperCase() ?? '')
}

function routeTitle(pathname: string): string {
  if (pathname.startsWith('/admin/approvals')) return 'approvals'
  if (pathname.startsWith('/admin/users')) return 'users'
  if (pathname.startsWith('/admin/grants')) return 'grants'
  if (pathname.startsWith('/admin/audit')) return 'audit'
  if (pathname.startsWith('/admin')) return 'admin'
  if (pathname.startsWith('/requests')) return 'requests'
  if (pathname.startsWith('/grants')) return 'grants'
  if (pathname.startsWith('/storage')) return 'storage'
  return 'overview'
}

export { Pill }
