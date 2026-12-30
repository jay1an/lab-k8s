import type { ComponentType, ReactNode } from 'react'
import { lazy, useLayoutEffect, useRef } from 'react'
import { routerOptions } from './lib/router'
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { ApiError } from './api'
import { PortalProvider, usePortal } from './portal/PortalProvider'
import { clearTrainingEntry } from './lib/trainingEntry'
import { TrainingAccess } from './portal/TrainingAccess'
import { StorageAccess } from './portal/StorageAccess'
import { ProjectInstallScope } from './portal/ProjectInstall'
import { WorkspaceDraftScope } from './portal/WorkspaceDraft'
import { TrainingPage } from './pages/TrainingPage'
import { AppShell } from './components/AppShell'
import { Alert, ErrorState, LoadingPage, PageHeader } from './components/ui'
import { copy } from './i18n/zh'
import { coderLoginHref } from './lib/session'
import { IS_IDENTITY } from './lib/environment'
import { OverviewPage } from './pages/OverviewPage'
import { StoragePage } from './pages/StoragePage'
import { ResourcesPage } from './pages/ResourcesPage'
import { WorkspacesPage } from './pages/WorkspacesPage'
import { WorkspaceCreatePage } from './pages/WorkspaceCreatePage'
import { SignedOutPage } from './pages/SignedOutPage'
import { SignInPage } from './pages/SignInPage'
import { LogoutErrorPage } from './components/LogoutErrorPage'

// Keep the route table in one place. Only fetch a secondary section when
// its first page is rendered. AdminGuard runs before the management import.
function lazyPage<K extends string>(load: () => Promise<Record<K, ComponentType>>, key: K) {
  return lazy(async () => {
    try {
      return { default: (await load())[key] }
    } catch {
      // A dropped connection must leave the sidebar and active task intact.
      return { default: () => <Alert tone="danger" title="页面加载失败"
        action={<button className="btn btn-secondary" onClick={() => window.location.reload()}>重新加载</button>} /> }
    }
  })
}

const GuidePage = lazyPage(() => import('./pages/GuidePage'), 'GuidePage')
const management = () => import('./pages/groups/management')
const AdminApprovalsPage = lazyPage(management, 'AdminApprovalsPage')
const AdminUsersPage = lazyPage(management, 'AdminUsersPage')
const AdminGPUPage = lazyPage(() => import('./pages/admin/AdminGPUPage'), 'AdminGPUPage')
const AdminUserPage = lazyPage(management, 'AdminUserPage')
const AdminGrantsPage = lazyPage(management, 'AdminGrantsPage')
const AdminAuditPage = lazyPage(management, 'AdminAuditPage')
const AdminImageRequestsPage = lazyPage(management, 'AdminImageRequestsPage')
const AdminEnvironmentsPage = lazyPage(management, 'AdminEnvironmentsPage')

const requests = () => import('./pages/groups/requests')
const RequestsPage = lazyPage(requests, 'RequestsPage')
const NewRequestPage = lazyPage(requests, 'NewRequestPage')
const RequestDetailPage = lazyPage(requests, 'RequestDetailPage')
const GrantsPage = lazyPage(requests, 'GrantsPage')

const environments = () => import('./pages/groups/environments')
const EnvironmentsPage = lazyPage(environments, 'EnvironmentsPage')
const ImageRequestPage = lazyPage(environments, 'ImageRequestPage')
const EnvironmentDetailPage = lazyPage(environments, 'EnvironmentDetailPage')

const basename = import.meta.env.BASE_URL.replace(/\/$/, '') || '/'

export default function App() {
  return (
    <PortalProvider>
      <BrowserRouter basename={basename} future={routerOptions}>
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

  if (logoutState.status === 'pending') return <LoadingPage label={copy.app.loggingOut} />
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
          {error instanceof ApiError && error.status === 409 && !IS_IDENTITY &&
            <button className="btn btn-ghost" type="button"
              onClick={startLogout}>退出登录</button>}
        </div>
      </div>
    )
  }

  return (
    <Routes>
      <Route element={<TrainingAccess><StorageAccess>
        <ProjectInstallScope key={me.subject.coder_user_id}><AppShell /></ProjectInstallScope>
      </StorageAccess></TrainingAccess>}>
        <Route index element={<OverviewPage />} />
        <Route path="resources" element={<ResourcesPage showAll={me.subject.is_admin} />} />
        <Route path="workspaces" element={<WorkspacesPage />} />
        <Route path="training" element={<TrainingPage />} />
        <Route path="training/new" element={<TrainingPage create />} />
        <Route path="training/:id" element={<TrainingPage />} />
        <Route path="guide" element={<GuidePage />} />
        <Route path="environments" element={<EnvironmentsPage />} />
        <Route path="environments/request" element={<ImageRequestPage />} />
        <Route path="environments/:environmentId" element={<EnvironmentDetailPage />} />
        <Route element={<WorkspaceDraftScope key={me.subject.coder_user_id} />}>
          <Route path="workspaces/new" element={<WorkspaceCreatePage />} />
          <Route path="requests" element={<RequestsPage />} />
          <Route path="requests/new" element={<NewRequestPage />} />
          <Route path="requests/:requestId" element={<RequestDetailPage />} />
          <Route path="grants" element={<GrantsPage />} />
          <Route path="storage" element={<StoragePage />} />
        </Route>
        <Route path="ssd" element={<StoragePage />} />
        <Route path="admin" element={<AdminGuard />}>
          <Route index element={<Navigate to="/admin/approvals" replace />} />
          <Route path="approvals" element={<AdminApprovalsPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="gpu" element={<AdminGPUPage />} />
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
