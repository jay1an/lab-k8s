import type { ReactNode } from 'react'
import { useLayoutEffect, useRef } from 'react'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { PortalProvider, usePortal } from './portal/PortalProvider'
import { clearTrainingEntry } from './lib/trainingEntry'
import { TrainingAccess } from './portal/TrainingAccess'
import { TrainingPage } from './pages/TrainingPage'
import { AppShell } from './components/AppShell'
import { Alert, ErrorState, LoadingPage, PageHeader } from './components/ui'
import { copy } from './i18n/zh'
import { coderLoginHref } from './lib/session'
import { IS_IDENTITY } from './lib/environment'
import { OverviewPage } from './pages/OverviewPage'
import { RequestsPage } from './pages/RequestsPage'
import { NewRequestPage } from './pages/NewRequestPage'
import { RequestDetailPage } from './pages/RequestDetailPage'
import { GrantsPage } from './pages/GrantsPage'
import { StoragePage } from './pages/StoragePage'
import { ResourcesPage } from './pages/ResourcesPage'
import { WorkspacesPage } from './pages/WorkspacesPage'
import { GuidePage } from './pages/GuidePage'
import { WorkspaceCreatePage } from './pages/WorkspaceCreatePage'
import { EnvironmentsPage } from './pages/EnvironmentsPage'
import { ImageRequestPage } from './pages/ImageRequestPage'
import { EnvironmentDetailPage } from './pages/EnvironmentDetailPage'
import { AdminApprovalsPage } from './pages/admin/AdminApprovalsPage'
import { AdminUsersPage } from './pages/admin/AdminUsersPage'
import { AdminUserPage } from './pages/admin/AdminUserPage'
import { AdminGrantsPage } from './pages/admin/AdminGrantsPage'
import { AdminAuditPage } from './pages/admin/AdminAuditPage'
import { AdminImageRequestsPage } from './pages/admin/AdminImageRequestsPage'
import { AdminEnvironmentsPage } from './pages/admin/AdminEnvironmentsPage'
import { SignedOutPage } from './pages/SignedOutPage'
import { SignInPage } from './pages/SignInPage'
import { LogoutErrorPage } from './components/LogoutErrorPage'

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
  const { me, loading, error, sessionExpired, reload, logoutState, startLogout } = usePortal()
  const location = useLocation()
  const hadSession = useRef(false)
  useLayoutEffect(() => {
    if (!me) return
    hadSession.current = true
    if (location.pathname !== '/training/new' || !new URLSearchParams(location.search).has('draft')) {
      clearTrainingEntry()
    }
  }, [me, location.pathname, location.search])

  if (logoutState.status === 'error') {
    return <LogoutErrorPage stage={logoutState.stage} message={logoutState.message} onRetry={startLogout} />
  }
  if (location.pathname === '/signed-out') return <SignedOutPage />
  if (loading) return <LoadingPage label="正在加载实验室访问信息…" />

  if (sessionExpired) {
    if (!IS_IDENTITY) return <SignInPage expired={hadSession.current} />
    return (
      <div className="standalone">
        <div className="preview-banner" role="status">
          <strong>{copy.app.identityBannerTitle}</strong> {copy.app.identityBannerBody}
        </div>
        <div className="standalone-card">
          <h1>{copy.app.identitySessionTitle}</h1>
          <p>{copy.app.identitySessionBody}</p>
          <a className="btn btn-primary" href={coderLoginHref()}>{copy.app.identitySignIn}</a>
        </div>
      </div>
    )
  }

  if (!me) {
    return (
      <div className="standalone">
        {IS_IDENTITY ? (
          <div className="preview-banner" role="status">
            <strong>{copy.app.identityBannerTitle}</strong> {copy.app.identityBannerBody}
          </div>
        ) : null}
        <div className="standalone-card standalone-wide">
          <PageHeader title={copy.app.name} />
          <ErrorState error={error} onRetry={reload} />
        </div>
      </div>
    )
  }

  return (
    <Routes>
      <Route element={<TrainingAccess><AppShell /></TrainingAccess>}>
        <Route index element={<OverviewPage />} />
        <Route path="resources" element={<ResourcesPage showAll={me.subject.is_admin} />} />
        <Route path="workspaces" element={<WorkspacesPage />} />
        <Route path="training" element={<TrainingPage />} />
        <Route path="training/new" element={<TrainingPage create />} />
        <Route path="training/:id" element={<TrainingPage />} />
        <Route path="guide" element={<GuidePage />} />
        <Route path="workspaces/new" element={<WorkspaceCreatePage />} />
        <Route path="environments" element={<EnvironmentsPage />} />
        <Route path="environments/request" element={<ImageRequestPage />} />
        <Route path="environments/:environmentId" element={<EnvironmentDetailPage />} />
        <Route path="requests" element={<RequestsPage />} />
        <Route path="requests/new" element={<NewRequestPage />} />
        <Route path="requests/:requestId" element={<RequestDetailPage />} />
        <Route path="grants" element={<GrantsPage />} />
        <Route path="storage" element={<StoragePage />} />
        <Route path="ssd" element={<StoragePage />} />
        <Route path="admin" element={<AdminGuard />}>
          <Route index element={<Navigate to="/admin/approvals" replace />} />
          <Route path="approvals" element={<AdminApprovalsPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="users/:userId" element={<AdminUserPage />} />
          <Route path="grants" element={<AdminGrantsPage />} />
          <Route path="audit" element={<AdminAuditPage />} />
          <Route path="environments" element={<AdminEnvironmentsPage />} />
          <Route path="image-requests" element={<AdminImageRequestsPage />} />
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
        <PageHeader title={copy.errors.permission} />
        <Alert tone="danger" title={copy.errors.adminRequired}>
          {copy.errors.adminRequiredBody}
          <span className="block-gap mono">{location.pathname}</span>
        </Alert>
        <a className="btn btn-secondary" href="/lab/">
          {copy.common.backToOverview}
        </a>
      </div>
    )
  }
  return <Outlet />
}

function NotFoundPage() {
  return (
    <div className="standalone-inline">
      <PageHeader title={copy.errors.pageNotFoundTitle} description={copy.errors.pageNotFoundBody} />
      <a className="btn btn-secondary" href="/lab/">
        {copy.common.backToOverview}
      </a>
    </div>
  )
}
