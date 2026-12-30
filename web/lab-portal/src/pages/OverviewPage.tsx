import { hasReadyHome } from '../lib/homeDisk'
import { grantWindow } from '../lib/grantWindow'
import { isCpuTemplate, isGpuTemplate, workspaceGpuLabel } from '../lib/workspaceHardware'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowUpRight, FolderCode, FileDown, FolderSync, Boxes, ChevronRight, Database, FolderOpen, HardDrive, Plus, RefreshCw, Clock3,
  Cpu, SquareTerminal, Terminal, TriangleAlert, ClipboardCheck, Users, FileText,
} from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import type { Home, Me } from '../api/types'
import { useWorkspaceList } from '../hooks/useWorkspaceList'
import { AccountBudget } from '../components/AccountBudget'
import { HomeCard } from '../components/HomeCard'
import { WorkspaceNotice } from '../components/WorkspaceSchedule'
import { WorkspaceAction } from '../components/WorkspaceAction'
import { WorkspaceShortcuts } from '../components/WorkspaceShortcuts'
import { safeCoderHref } from '../lib/safeLink'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import { CopyButton } from '../components/CopyButton'
import { Alert, PageHeader, Skeleton } from '../components/ui'
import { formatResourceBytes, formatDateTime, poolLabel, tierLabel } from '../lib/format'
import { refreshPortalData } from '../lib/refresh'
import { copy, workspaceStatusZh } from '../i18n/zh'
import { awaitingFirstHome, cpuCreationBlocker } from '../lib/pool_access'
import { useStorageAccess } from '../portal/StorageAccess'
import { useCloudLinks } from '../portal/useCloudLinks'
import { PersonalDiskUsage } from '../components/PersonalDiskUsage'
import { approvedRun, grantTaskLink } from '../lib/trainingCapacity'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { grantSummary } from '../components/GrantActivity'
import { OverviewRequests, useOverviewRequests } from './OverviewRequests'
import { OverviewCompute } from './OverviewCompute'
import './overview.css'

function Retry({ onRetry, children }: { onRetry: () => void; children: string }) {
  return <div className="desk-empty" role="status"><TriangleAlert aria-hidden="true" /> {children}
    <button className="btn btn-small btn-secondary" onClick={onRetry}>重试</button>
  </div>
}

function Work() {
  const { env } = usePortal()
  const [focus, setFocus] = useState('')
  const list = useWorkspaceList(focus)
  const items = list.items.slice(0, 4)
  const policy = resolveLinkPolicy(env?.mode)
  return <section className="desk-panel desk-work">
    <header><h2>我的工作区</h2><Link to="/workspaces">全部工作区<ChevronRight /></Link></header>
    {list.error ? <Retry onRetry={list.refresh}>暂时无法读取工作区</Retry> :
      list.loading && !items.length ? <Skeleton lines={3} /> :
      items.length ? <div className="desk-lines">
        {items.map(({ row, snapshot }) => {
          const spec = row.spec
          const total = (row.base_gpu_cards ?? 0) + (row.extra_gpu_cards ?? row.gpu_extra_cards ?? 0)
          const gpu = total > 0 || isGpuTemplate(snapshot?.slug)
          const running = row.status === 'running'
          const ready = running && row.agent_status === 'connected'
          const pending = list.waiting === row.id
          const status = pending ? '已提交' : running && !ready ?
            row.agent_status === 'disconnected' ? '连接中断' : '正在连接' : workspaceStatusZh(row.status)
          const model = workspaceGpuLabel(snapshot?.slug)
          const label = spec ? spec.cpu_millicores / 1000 + ' 核 · ' + formatResourceBytes(spec.memory_bytes)
            + (total ? ' · ' + model + ' × ' + total : '') : snapshot?.personal ? '个人镜像' : gpu ? model :
              isCpuTemplate(snapshot?.slug) ? 'CPU' : ''
          const to = '/workspaces?selected=' + encodeURIComponent(row.id)
          return <article key={row.id} className="desk-workspace">
            <div className="desk-identity">
              <Link className="desk-work-open" to={to}>
                <span className={'desk-glyph' + (ready ? ' active' : '')}>{gpu ? <Cpu /> : <SquareTerminal />}</span>
                <span className="desk-row-text"><strong>{row.name}</strong>
                  <small><span className={'desk-state is-' + (pending || running && !ready ? 'starting' : row.status)}>{status}</span>
                    {label && <span>{label}</span>}</small>
                  {snapshot?.autoStopAt && <small className="ws-deadline">预计停止 {formatDateTime(snapshot.autoStopAt)}</small>}
                </span>
              </Link>
              {!pending && snapshot && <WorkspaceAction key={snapshot.build} row={snapshot}
                changed={id => { setFocus(id); list.changed(id) }} coderHref={safeCoderHref(row.coder_url, policy)} />}
              <Link to={to} className="desk-detail" aria-label={row.name + ' 工作区详情'}><ChevronRight /></Link>
            </div>
            {!pending && snapshot && (snapshot.autoStopAt || row.gpu_release_suggested) &&
              <WorkspaceNotice key={snapshot.build + (snapshot.autoStopAt ?? '')} row={snapshot} suggestRelease={row.gpu_release_suggested} />}
            {ready && !pending && <WorkspaceShortcuts key={[row.owner_id, row.id, snapshot?.build].join('/')} row={row} to={to} />}
          </article>
        })}
      </div> : <div className="desk-empty"><Terminal aria-hidden="true" />还没有工作区</div>}
  </section>
}

function AcademicDesk({ files = false }: { files?: boolean }) {
  const cloud = useCloudLinks()
  if (!cloud.enabled) return <Alert tone="warning">网盘入口暂时关闭</Alert>
  return <section className="desk-panel desk-files">
    <header><h2>论文归档</h2></header>
    <div className="desk-shortcuts academic-links">
      {cloud.review && <>
        <a href={cloud.review} target="_blank" rel="noopener noreferrer"><ClipboardCheck />待我审核<ArrowUpRight /></a>
        <a href={cloud.students} target="_blank" rel="noopener noreferrer"><Users />我的学生<ArrowUpRight /></a>
      </>}
      {cloud.mine && <a href={cloud.mine} target="_blank" rel="noopener noreferrer">
        <FileText />我的论文<ArrowUpRight />
      </a>}
      {files && <a href={cloud.files} target="_blank" rel="noopener noreferrer"><FolderOpen />我的文件<ArrowUpRight /></a>}
    </div>
  </section>
}

function Files() {
  const cloud = useCloudLinks()
  if (!cloud.enabled) return null
  return <section className="desk-panel desk-files">
    <header>
      <h2>Nextcloud 网盘</h2>
      <a href={cloud.files} aria-label="打开 Nextcloud 网盘" target="_blank" rel="noopener noreferrer">
        我的文件<ArrowUpRight />
      </a>
    </header>
    <div className="desk-shortcuts">
      {cloud.projects && <>
        <a href={cloud.projects} target="_blank" rel="noopener noreferrer"><FolderCode />我的项目<ArrowUpRight /></a>
        <a href={cloud.results} target="_blank" rel="noopener noreferrer"><FileDown />训练结果<ArrowUpRight /></a>
      </>}
      {cloud.exchange && <a href={cloud.exchange} target="_blank" rel="noopener noreferrer"><FolderSync />我的实验文件<ArrowUpRight /></a>}
      {cloud.library && (cloud.datasets && cloud.models ? <>
        <a href={cloud.datasets} aria-label="打开公共数据集" target="_blank" rel="noopener noreferrer"><Database />公共数据集<ArrowUpRight /></a>
        <a href={cloud.models} aria-label="打开公共模型" target="_blank" rel="noopener noreferrer"><Boxes />公共模型<ArrowUpRight /></a>
      </> : <p className="desk-note">公共库直达入口已关闭。可在 Nextcloud 网盘内浏览有权限的目录。</p>)}
      {cloud.mine && !cloud.review && <a href={cloud.mine} target="_blank" rel="noopener noreferrer"><FileText />我的论文<ArrowUpRight /></a>}
    </div>
  </section>
}

function Disk({ me }: { me: Me }) {
  const { access } = useStorageAccess()
  const { projects, exchange } = useCloudLinks()
  const { disk_usage: disk, quota }: Home = me.home
  const capacity = quota.hard_limit_bytes ?? me.usage.limits.home_bytes
  return <Link to="/storage" className="desk-panel desk-disk">
    <span className="desk-glyph"><HardDrive /></span>
    <span className="desk-row-text"><strong>工作区个人盘</strong>
      {access && !projects && !exchange && <small>上传和下载个人文件</small>}
      <PersonalDiskUsage compact quota={quota} disk={disk} capacity={capacity} />
    </span>
    <ChevronRight className="desk-next" />
  </Link>
}

function PendingSetup({ me }: { me: Me }) {
  const { username } = me.subject
  const failed = me.home.status === 'FAILED'
  const waiting = me.home.status === 'NOT_CONFIGURED'
  const cloud = useCloudLinks()
  const title = waiting ? '等待管理员开通开发环境' : failed ? '个人盘准备失败' : '正在准备个人盘'
  return <section className="desk-panel desk-welcome">
    <div className="welcome-status" role="status">
      {waiting ? <Clock3 aria-hidden /> : <HardDrive aria-hidden />}
      <div><h2>{title}</h2>
        <p>{failed ? '请联系管理员重试，已有账号无需重新注册。'
          : '开通后即可新建工作区。本页会自动更新。'}</p>
      </div>
    </div>
    <div className="welcome-account">
      <span>@{username}</span>
      <CopyButton value={username} label="复制账号" />
    </div>
    {cloud.enabled && <a className="welcome-cloud" href={cloud.files} target="_blank" rel="noopener noreferrer">
      <FolderOpen aria-hidden />打开 Nextcloud 网盘<ArrowUpRight aria-hidden />
    </a>}
  </section>
}

function TemporaryGrants({ me }: { me: Me }) {
  const access = useTrainingAccess()
  const now = Date.now()
  const current = me.grants.flatMap(g => {
    const phase = grantWindow(g, me.subject.coder_user_id, now)
    return phase === 'active' || phase === 'planned' ? [{ g, phase }] : []
  })
  if (!current.length) return null
  return <section className="desk-panel desk-grants">
    <header><h2>临时授权</h2><Link to="/grants">全部授权<ChevronRight /></Link></header>
    {current.slice(0, 3).map(({ g, phase }) => {
      const training = g.spec.gpu_scope === 'training'
      const offer = training && access.enabled && !access.error ? approvedRun(me, g.id, now) : null
      return <div key={g.id}>
        <strong>{training ? grantSummary(g) : poolLabel(g.spec.pool)}</strong>
        <p className="desk-note">{phase === 'planned' ? formatDateTime(g.valid_from) + ' 生效' :
          formatDateTime(g.valid_until) + (training ? ' 前开始' : ' 到期')}</p>
        {g.workspace_id && !training && <p className="desk-note">仅限绑定的工作区</p>}
        {offer && <Link className="desk-sample" {...grantTaskLink(g)}>
          填入任务 · {offer.minutes} 分钟<ChevronRight aria-hidden />
        </Link>}
      </div>
    })}
  </section>
}

function Dashboard({ me, ready, review }: { me: Me; ready: boolean; review: boolean }) {
  const { subject } = me
  const { releasing } = usePortal()
  const query = useOverviewRequests(me)
  const mine = query.data?.mine ?? []
  const pendingTraining = mine.some(r => r.pool === 'gpu-standard' && r.use === 'training')
  const pendingWorkspace = mine.some(r => r.pool === 'gpu-standard' && r.use === 'workspace')
  return <div className="desk-grid">
    <div className="desk-col">
      <OverviewRequests admin={subject.is_admin} query={query} />
      <Work />
      <OverviewCompute me={me} awaitingApproval={pendingTraining} />
      {review && <AcademicDesk />}
      <Files />
    </div>
    <div className="desk-col">
      <TemporaryGrants me={me} />
      <AccountBudget me={me} waiting={pendingWorkspace} releasing={!!releasing?.length} />
      {ready && <Disk me={me} />}
      <details className="desk-account">
        <summary>{copy.overview.accountDetails}</summary>
        <p>{subject.display_name || subject.username} · {tierLabel(subject.tier)}</p>
        {subject.tier === 'advanced' && !subject.is_admin ? <p>{copy.overview.allPoolTitle}</p> : null}
        <p>{copy.overview.stableId}</p>
        <code>{subject.coder_user_id}</code> <CopyButton value={subject.coder_user_id} />
      </details>
    </div>
  </div>
}

export function OverviewPage() {
  const { me } = usePortal()
  const cloud = useCloudLinks()
  useVisibleMeRefresh()
  if (!me) return null
  const { subject, usage, home, pools } = me
  const closed = cpuCreationBlocker(me, pools.find(p => p.id === 'cpu'))
  const ready = hasReadyHome(home)
  const active = subject.status === 'active'
  const teacher = subject.academic_role === 'teacher' || subject.academic_role === 'both'
  if (teacher && awaitingFirstHome(me) && home.status === 'NOT_CONFIGURED') {
    return <div className="desk teacher-desk">
      <PageHeader title="导师工作台" />
      <AcademicDesk files />
    </div>
  }
  if (awaitingFirstHome(me)) {
    return <div className="desk">
      <PageHeader title={copy.overview.title} actions={
        <button type="button" className="btn btn-secondary" onClick={refreshPortalData}><RefreshCw />刷新状态</button>
      } />
      <PendingSetup me={me} />
      {cloud.papers && <AcademicDesk />}
    </div>
  }
  return <div className="desk">
    <PageHeader title={copy.overview.title} actions={<>
      <button className="btn btn-ghost icon-button" type="button" title="刷新" aria-label="刷新" onClick={refreshPortalData}><RefreshCw /></button>
      {active && !closed ? <Link className="btn btn-primary" to="/workspaces/new?pool=cpu"><Plus />新建工作区</Link> : null}
    </>} />
    {!active ? <Alert tone="danger" title={copy.overview.suspendedTitle}>{copy.overview.suspendedBody}</Alert> : null}
    {!ready ? <HomeCard home={home} limitBytes={usage.limits.home_bytes} isAdmin={subject.is_admin} /> :
      closed && active ? <Alert tone="warning">{closed}</Alert> : null}
    {active && <Dashboard me={me} ready={ready} review={!!cloud.review} />}
  </div>
}
