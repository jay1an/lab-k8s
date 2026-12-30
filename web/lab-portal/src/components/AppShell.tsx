import { Suspense, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Skeleton } from './ui'
import { ArrowUpRight, Box, Boxes, CircleHelp, ClipboardPen, Cloud, Cpu, Database, HardDrive, Inbox, KeyRound,
  FileDown, FolderCode, FolderSync, Layers, LayoutDashboard, LayoutTemplate, ListChecks, LogOut, Menu, Monitor, Moon, PanelsTopLeft, ScrollText,
  Server, ShieldCheck, SquareTerminal, Sun, Users, X, ChartNoAxesColumn } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useTrainingProgress } from '../portal/TrainingProgress'
import { trainingStatus } from '../api/training'
import { TaskActivity, TaskFinished } from './TaskAlerts'
import { usePortal } from '../portal/PortalProvider'
import { awaitingFirstHome } from '../lib/pool_access'
import type { Persona } from '../api/fixtures'
import type { ResourceScenario } from '../api/resources-fixtures'
import { copy } from '../i18n/zh'
import { useCloudLinks } from '../portal/useCloudLinks'
import { IS_IDENTITY, IS_REVIEW } from '../lib/environment'


const personaZh: Record<Persona, string> = {
  basic: 'CPU 工作区',
  gpu: 'GPU 工作区',
  advanced: '多种计算资源',
  admin: '平台管理员',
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

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
}

const work: NavItem[] = [
  { to: '/', label: copy.nav.overview, icon: LayoutDashboard, end: true },
  { to: '/workspaces', label: copy.nav.workspaces, icon: SquareTerminal },
  { to: '/environments', label: '环境与镜像', icon: Box },
  { to: '/storage', label: '个人磁盘', icon: HardDrive },
]
const quota: NavItem[] = [
  { to: '/resources', label: copy.nav.resources, icon: Server },
  { to: '/requests', label: copy.nav.requests, icon: ClipboardPen },
  { to: '/grants', label: copy.nav.grants, icon: KeyRound },
]
const adminNav: NavItem[] = [
  { to: '/admin/approvals', label: copy.nav.approvals, icon: ListChecks },
  { to: '/admin/users', label: copy.nav.users, icon: Users },
  { to: '/admin/gpu', label: 'GPU 用量', icon: ChartNoAxesColumn },
  { to: '/admin/grants', label: copy.nav.adminGrants, icon: ShieldCheck },
  { to: '/admin/audit', label: copy.nav.audit, icon: ScrollText },
  { to: '/admin/image-requests', label: copy.environments.adminTitle, icon: Inbox },
  { to: '/admin/environments', label: '环境与版本', icon: Layers },
]
const gpuTask: NavItem = { to: '/training', label: 'GPU 任务', icon: Cpu }
const guide: NavItem = { to: '/guide', label: copy.nav.guide, icon: CircleHelp }

function NavItemLink({ item: { to, icon: Icon, label, end } }: { item: NavItem }) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => 'nav-link' + (isActive ? ' nav-link-active' : '')}>
      <Icon aria-hidden="true" />{label}
      {to === gpuTask.to && <TaskActivity />}
    </NavLink>
  )
}

function NavSection({ title, items, children }: { title: string; items: NavItem[]; children?: ReactNode }) {
  return (
    <nav aria-label={title} className="nav-section nav-group">
      <p className="nav-title">{title}</p>
      {items.map(item => <NavItemLink key={item.to} item={item} />)}
      {children}
    </nav>
  )
}

function NavExternal({ href, icon: Icon, label, context, newTab, name }: {
  href: string; icon: LucideIcon; label: string; context?: string; newTab?: boolean; name?: string
}) {
  return <a className="nav-link" href={href} aria-label={name} target={newTab ? '_blank' : undefined} rel={newTab ? 'noopener noreferrer' : undefined}>
    <Icon aria-hidden="true" /><span className="nav-label">{label}</span>{context && <span className="sr-only"> · {context}</span>}
    <ArrowUpRight className="exit-arrow" aria-hidden="true" />
  </a>
}

type Scheme = 'auto' | 'light' | 'dark'
export function ThemeButton() {
  const [scheme, setScheme] = useState<Scheme>(() => {
    try {
      const value = localStorage.getItem('lab-portal.theme')
      if (value === 'dark' || value === 'light') return value
    } catch { /* browser storage is optional */ }
    return 'auto'
  })
  useLayoutEffect(() => {
    const system = window.matchMedia?.('(prefers-color-scheme: dark)')
    const apply = () => {
      document.documentElement.dataset.theme = scheme === 'auto' ? (system?.matches ? 'dark' : 'light') : scheme
    }
    apply()
    system?.addEventListener?.('change', apply)
    try { localStorage.setItem('lab-portal.theme', scheme) } catch { /* session only */ }
    return () => system?.removeEventListener?.('change', apply)
  }, [scheme])
  const label = { auto:'跟随系统', light:'浅色', dark:'深色' }
  const Icon = { auto: Monitor, light: Sun, dark: Moon }[scheme]
  const next = ({ auto:'light', light:'dark', dark:'auto' } as const)[scheme]
  const title = '当前' + label[scheme] + '，切换至' + label[next]
  return <button type="button" className="shell-icon" title={title} aria-label={title} onClick={() => setScheme(next)}>
    <Icon aria-hidden="true" />
  </button>
}

export function BrandMark() {
  return <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true" fill="currentColor">
      <path d="M3 6.5 15.5 1v6.5L3 13zm14.5 2L29 3.5V10l-11.5 5zm-14.5 7 12.5-5.6v6.6L3 22zm14.5 2L29 12.4V19l-11.5 5zM3 24.4l12.5-5.5v6.6L3 31z" />
  </svg>
}

function Brand() {
  return <Link to="/" className="brand">
    <BrandMark />
    <strong>{copy.app.name}</strong>
  </Link>
}

function ServiceLinks({ coder, root }: { coder: boolean; root: string }) {
  if (!coder && !root) return null
  return <nav aria-label="服务入口" className="nav-services">
    {root && <NavExternal href={root} icon={Cloud} label="网盘" context="打开 Nextcloud 网盘" newTab />}
    {coder && <NavExternal href="/workspaces" icon={PanelsTopLeft} label={copy.nav.coder} name={copy.nav.coderWorkspaces} />}
  </nav>
}

function CloudFolders({ links }: { links: ReturnType<typeof useCloudLinks> }) {
  if (!links.papers && !links.projects && !links.exchange && !links.library) return null
  return <nav className="nav-section nav-folders" aria-label="Nextcloud 网盘">
    <p className="nav-title">Nextcloud 网盘<ArrowUpRight aria-hidden="true" /></p>
    {links.projects && <>
      <NavExternal href={links.projects} icon={FolderCode} label="我的项目" context="在 Nextcloud 中打开" newTab />
      <NavExternal href={links.results} icon={FileDown} label="训练结果" context="在 Nextcloud 中打开" newTab />
    </>}
    {links.exchange && <NavExternal href={links.exchange} icon={FolderSync} label="我的实验文件" context="在 Nextcloud 中打开" newTab />}
    {links.papers && <NavExternal href={links.papers} icon={ScrollText} label="论文归档" context="在 Nextcloud 中打开" newTab />}
    {links.students && <NavExternal href={links.students} icon={Users} label="我的学生" newTab />}
    {links.library && <>
      <NavExternal href={links.datasets || links.root} icon={Database} label="公共数据集" newTab />
      <NavExternal href={links.models || links.root} icon={Boxes} label="公共模型" newTab />
    </>}
  </nav>
}

function Sidebar() {
  const { me, startLogout, logoutState } = usePortal()
  const { enabled } = useTrainingAccess()
  const links = useCloudLinks()
  const loggingOut = logoutState.status === 'pending'
  const waiting = me?.subject.status !== 'active' || awaitingFirstHome(me)
  const role = me?.subject.academic_role
  const teacher = role === 'teacher' || role === 'both'
  const label = role === 'both' ? '导师 · 学生' : teacher ? '导师' : role === 'student' ? '学生' : ''
  const workLinks = waiting ? [work[0]] : enabled ? [...work.slice(0, 2), gpuTask, ...work.slice(2)] : work
  const display = me?.subject.display_name || me?.subject.username || ''
  return <>
    <ServiceLinks coder={!waiting} root={links.root} />
    <div className="sidebar-scroll">
      <nav className="nav-section" aria-label="工作台">
        {workLinks.map(item => <NavItemLink key={item.to} item={item} />)}
      </nav>
      {!waiting && <NavSection title="计算资源" items={quota}>
        <NavExternal href="/templates" icon={LayoutTemplate} label={copy.nav.templates} />
      </NavSection>}
      {me?.subject.status === 'active' && me.subject.is_admin && <NavSection title={copy.nav.admin} items={adminNav} />}
      <CloudFolders links={links} />
    </div>
    <div className="sidebar-footer">
      <NavItemLink item={guide} />
      {me ? <div className="identity-chip">
        <span className="avatar" aria-hidden="true">{initials(display)}</span>
        <span className="identity-text">
          <strong title={display}>{display}</strong>
          <span className="muted small">{me.subject.is_admin ? '平台管理员' : label || '@' + me.subject.username}</span>
        </span>
        <button type="button" className="shell-icon" title={copy.app.logout} onClick={startLogout} disabled={loggingOut}
          aria-label={loggingOut ? copy.app.loggingOut : copy.app.logout}><LogOut aria-hidden="true" /></button>
      </div> : null}
    </div>
  </>
}

export function AppShell({ children }: { children?: ReactNode }) {
  const { env } = usePortal()
  const location = useLocation()
  const dialog = useRef<HTMLDialogElement>(null)
  const compact = useSyncExternalStore(watchWidth, compactWidth, () => false)
  const active = [...work, gpuTask, ...quota, ...adminNav, guide].find(item => item.to === location.pathname ||
    (item.to !== '/' && location.pathname.startsWith(item.to + '/')))
  const title = active?.label || copy.app.name
  const { running, finished } = useTrainingProgress()
  const activity = (finished ?? running)?.status
  useEffect(() => {
    const name = title === copy.app.name ? title : title + ' · ' + copy.app.name
    document.title = (activity ? 'GPU ' + trainingStatus[activity] + ' · ' : '') + name
    return () => { document.title = copy.app.name }
  }, [activity, title])
  // Reset a new route before a child restores its reading position.
  useLayoutEffect(() => {
    if (dialog.current?.open) dialog.current.close()
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0
  }, [location.pathname])
  return (
    <div className="shell">
      <a className="skip-nav" href="#main">跳到正文</a>
      {compact ? <>
        <header className="compact-bar">
          <button type="button" className="shell-icon" onClick={() => dialog.current?.showModal()}
            aria-label="打开导航" aria-haspopup="dialog"><Menu aria-hidden="true" /></button>
          <Brand /><ThemeButton />
        </header>
        <dialog className="mobile-nav" aria-label="导航" ref={dialog}
          onClick={event => {
            if ((event.target as Element).closest('a')) dialog.current?.close()
            if (event.target === dialog.current && event.clientX > event.currentTarget.getBoundingClientRect().right) dialog.current?.close()
          }}>
          <div className="sidebar">
            <div className="sidebar-top"><Brand />
              <button type="button" className="shell-icon" aria-label="关闭导航" onClick={() => dialog.current?.close()}><X aria-hidden="true" /></button>
            </div>
            <Sidebar />
          </div>
        </dialog>
      </> : <aside className="sidebar">
        <div className="sidebar-top"><Brand /><ThemeButton /></div>
        <Sidebar />
      </aside>}

      <main className="main" id="main" tabIndex={-1}>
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
        <div className="main-inner">
          <TaskFinished />
          <Suspense fallback={<Skeleton lines={5} />}>{children ?? <Outlet />}</Suspense>
        </div>
      </main>
    </div>
  )
}

function initials(name: string): string {
  const parts = name.split(/[\s._-]+/).filter(Boolean)
  if (parts.length === 1) return (parts[0] ?? '?').slice(0, 1).toUpperCase()
  return (parts[0]?.[0] ?? '?').toUpperCase() + (parts[1]?.[0]?.toUpperCase() ?? '')
}

function compactWidth() {
  return typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 900px)').matches
}

function watchWidth(change: () => void) {
  if (typeof window.matchMedia !== 'function') return () => {}
  const query = window.matchMedia('(max-width: 900px)')
  query.addEventListener?.('change', change)
  return () => query.removeEventListener?.('change', change)
}
