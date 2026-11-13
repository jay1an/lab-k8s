import type { ReactNode } from 'react'
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { BrowserRouter } from 'react-router-dom'
import { PortalProvider, usePortal } from './portal/PortalProvider'
import { AppShell } from './components/AppShell'
import { ErrorState, LoadingPage, PageHeader } from './components/ui'
import { OverviewPage } from './pages/OverviewPage'
import { RequestsPage } from './pages/RequestsPage'
import { NewRequestPage } from './pages/NewRequestPage'
import { RequestDetailPage } from './pages/RequestDetailPage'
import { GrantsPage } from './pages/GrantsPage'
import { StoragePage } from './pages/StoragePage'
import { AdminApprovalsPage } from './pages/admin/AdminApprovalsPage'
import { AdminUsersPage } from './pages/admin/AdminUsersPage'
import { AdminUserPage } from './pages/admin/AdminUserPage'
import { AdminGrantsPage } from './pages/admin/AdminGrantsPage'
import { AdminAuditPage } from './pages/admin/AdminAuditPage'

const basename = import.meta.env.BASE_URL.replace(/\/$/, '') || '/'

export default function App() {
  return (
    <PortalProvider>
      <BrowserRouter basename={basename}>
        <AppRoutes />
      </BrowserRouter>
    </PortalProvider>
  )
}

function AppRoutes() {
  const { me, loading, error, sessionExpired, reload } = usePortal()

  if (loading) return <LoadingPage label="Loading your Lab access…" />

  if (sessionExpired) {
    return (
      <div className="standalone">
        <div className="standalone-card">
          <h1>Session expired</h1>
          <p>
            The Lab API did not accept your Coder session. Sign in again in Coder and reopen this page. The portal never
            reads or stores your Coder session cookie.
          </p>
          <a className="btn btn-primary" href="/">
            Sign in with Coder
          </a>
        </div>
      </div>
    )
  }

  if (!me) {
    return (
      <div className="standalone">
        <div className="standalone-card standalone-wide">
          <PageHeader title="Lab Portal" description="This page needs a Coder session and a reachable Lab API." />
          <ErrorState error={error} onRetry={reload} />
        </div>
      </div>
    )
  }

  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<OverviewPage />} />
        <Route path="requests" element={<RequestsPage />} />
        <Route path="requests/new" element={<NewRequestPage />} />
        <Route path="requests/:requestId" element={<RequestDetailPage />} />
        <Route path="grants" element={<GrantsPage />} />
        <Route path="storage" element={<StoragePage />} />
        <Route path="admin" element={<AdminGuard />}>
          <Route index element={<Navigate to="/admin/approvals" replace />} />
          <Route path="approvals" element={<AdminApprovalsPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="users/:userId" element={<AdminUserPage />} />
          <Route path="grants" element={<AdminGrantsPage />} />
          <Route path="audit" element={<AdminAuditPage />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

function AdminGuard(): ReactNode {
  const { me } = usePortal()
  const location = useLocation()
  if (!me?.subject.is_admin) {
    return (
      <div className="standalone-inline">
        <PageHeader title="Permission denied" />
        <div className="alert alert-danger" role="alert">
          <div className="alert-body">
            <strong className="alert-title">Platform Admin permission is required</strong>
            <div className="alert-text">
              <p>
                <span className="mono">{location.pathname}</span> is restricted to Platform Admins. Compute tier
                (including All-Pool Member) never grants admin access.
              </p>
              <p>The backend enforces this on every admin endpoint; hiding the navigation is only a convenience.</p>
            </div>
          </div>
        </div>
        <a className="btn btn-secondary" href="/lab/">
          Back to overview
        </a>
      </div>
    )
  }
  return <Outlet />
}

function NotFoundPage() {
  return (
    <div className="standalone-inline">
      <PageHeader title="Page not found" description="The link may be outdated or the object may have been removed." />
      <a className="btn btn-secondary" href="/lab/">
        Back to overview
      </a>
    </div>
  )
}
