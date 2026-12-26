import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowUpRight, FolderSync, Boxes, ChevronRight, Database, FolderOpen, HardDrive, Plus, RefreshCw, Clock3,
  Cpu, Pencil, SquareTerminal, Terminal, TriangleAlert, ClipboardCheck, Users, FileText,
} from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useHasTaskDraft } from '../portal/TaskDraft'
import { useTrackJob } from '../portal/TrainingProgress'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useAsync } from '../hooks/useAsync'
import { r15Client } from '../api/r15-adapter'
import type { Home, Me, UsageView } from '../api/types'
import { isRunningJob, trainingStatus } from '../api/training'
import { useWorkspaceList } from '../hooks/useWorkspaceList'
import { quotaRows } from '../components/QuotaGrid'
import { HomeCard } from '../components/HomeCard'
import { WorkspaceDeadline } from '../components/WorkspaceSchedule'
import { WorkspaceAction } from '../components/WorkspaceAction'
import { WorkspaceShortcuts } from '../components/WorkspaceShortcuts'
import { safeCoderHref } from '../lib/safeLink'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import { trainingCapacity, trainingRequest } from '../lib/trainingCapacity'
import { displayProject, initialDraft } from '../lib/trainingInput'
import { CopyButton } from '../components/CopyButton'
import { Alert, PageHeader, Skeleton } from '../components/ui'
import { formatBytes, formatDateTime, poolLabel, tierLabel } from '../lib/format'
import { refreshPortalData } from '../lib/refresh'
import { copy, workspaceStatusZh } from '../i18n/zh'
import { awaitingFirstHome, cpuCreationBlocker } from '../lib/pool_access'
import { hasProjectViews, hasCloudExchange } from '../lib/storageAccess'
import { useStorageAccess } from '../portal/StorageAccess'
import { PersonalDiskUsage } from '../components/PersonalDiskUsage'
import { cloudDriveConfig, cloudFilesUrl, personalFolderUrl, paperUrl } from '../lib/cloudDrive'
import './overview.css'

const standard = '/requests/new?pool=gpu-standard'

function Retry({ onRetry, children }: { onRetry: () => void; children: string }) {
  return <div className="desk-empty" role="status"><TriangleAlert aria-hidden="true" /> {children}
    <button className="btn btn-small btn-secondary" onClick={onRetry}>重试</button>
  </div>
}

function AccountBudget({ usage, premium }: { usage: UsageView; premium: boolean }) {
  const { releasing } = usePortal()
  const rows = quotaRows(usage).filter(row => row.key !== 'gpu-premium' || premium || row.used || row.reserved)
  const measured = usage.usage_source !== 'unknown'
  return <section className="desk-panel desk-budget">
    <header><h2>额度</h2><Link to={standard}>申请资源<ChevronRight /></Link></header>
    {usage.over_budget ? <Alert tone="danger" title={copy.quota.overTitle}>请先释放部分资源。</Alert> : null}
    {!measured || usage.usage_source === 'mixed' ? <p className="desk-warn">{measured ? '部分用量仍在更新' : '用量暂不可用'}</p> : null}
    <dl>
      {rows.map(row => {
        const { key, limit, remaining, used, reserved, format } = row
        const known = measured && remaining != null && limit != null && used != null && reserved != null
        const unit = key === 'workspaces' ? ' 个' : key.startsWith('gpu') ? ' 张' : ''
        const display = (n: number) => key === 'cpu' ? n / 1000 + ' 核' : key === 'memory' && !n ? '0 GiB' : format(n) + unit
        const usedRatio = known && limit > 0 ? Math.min(1, used / limit) : 0
        const heldRatio = known && limit > 0 ? Math.min(1 - usedRatio, reserved / limit) : 0
        return <div className="desk-meter" key={key}>
          <dt>{key === 'workspaces' ? '工作区' : row.label}</dt>
          <dd>{limit == null ? '未配置' : known ? <>
            <strong>{display(used + reserved)}</strong> / {display(limit)}
          </> : '未知'}</dd>
          {known && limit > 0 ? <div className="desk-track" aria-hidden="true">
            <span style={{ width: usedRatio * 100 + '%' }} /><span style={{ width: heldRatio * 100 + '%' }} />
          </div> : null}
          {known && reserved > 0 ? <small>含预留 {display(reserved)}</small> : null}
        </div>
      })}
    </dl>
    <p className="desk-note" role="status">{releasing?.length ? "正在核对额度…" : "已占用 / 个人上限"}</p>
  </section>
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
          const gpu = total > 0 || snapshot?.slug === 'lab-gpu-t4'
          const running = row.status === 'running'
          const ready = running && row.agent_status === 'connected'
          const pending = list.waiting === row.id
          const status = pending ? '已提交' : running && !ready ?
            row.agent_status === 'disconnected' ? '连接中断' : '正在连接' : workspaceStatusZh(row.status)
          const label = spec ? spec.cpu_millicores / 1000 + ' 核 · ' + formatBytes(spec.memory_bytes)
            + (total ? ' · T4 × ' + total : '') : snapshot?.personal ? '个人镜像' : gpu ? 'GPU · T4' :
              snapshot?.slug === 'lab-cpu-small' ? 'CPU' : ''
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
            {!pending && snapshot?.autoStopAt && <WorkspaceDeadline key={snapshot.build + snapshot.autoStopAt} row={snapshot}/>}
            {ready && !pending && <WorkspaceShortcuts key={[row.owner_id, row.id, snapshot?.build].join('/')} row={row} to={to} />}
          </article>
        })}
      </div> : <div className="desk-empty"><Terminal aria-hidden="true" />还没有工作区</div>}
  </section>
}

function Compute({ me }: { me: Me }) {
  const { api } = usePortal()
  const { enabled } = useTrainingAccess()
  const saved = useHasTaskDraft()
  const id = me.subject.coder_user_id
  const { usage, reserved } = me.usage
  const cards = useAsync(() => r15Client(api).listGPUTypes(),
    [api, id, usage.gpu_standard, reserved.gpu_standard], id)
  const quota = useAsync(() => api.getGpuAuthorizations?.() ?? Promise.resolve(null),
    [api, id, usage.gpu_standard, reserved.gpu_standard], id)
  const jobs = useAsync(() => enabled ? api.listTrainingJobs!({ limit: 1 }) : Promise.resolve(null), [api, enabled, id], id)
  const active = enabled && !jobs.error ? jobs.data?.items.find(isRunningJob) : undefined
  const recent = active ?? (enabled && !jobs.error ? jobs.data?.items[0] : undefined)
  useTrackJob(recent)
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState !== 'visible') return
      cards.reload()
      quota.reload()
      if (enabled) jobs.reload()
    }
    const timer = window.setInterval(refresh, active ? 7000 : 30000)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [active?.id, cards.reload, enabled, jobs.reload, quota.reload])
  const tier = cards.error ? undefined : cards.data?.tiers?.standard
  const total = tier?.total ?? -1
  const free = tier?.available ?? -1
  const known = tier?.capacity_known && Number.isInteger(total) && total > 0 && Number.isInteger(free) && free >= 0 && free <= total
  const open = me.pools.find(p => p.id === 'gpu-standard')?.open
  const title = enabled ? 'GPU 任务' : '集群 GPU'
  const pool = !quota.error ? quota.data?.pools?.['gpu-standard'] : undefined
  const mine = pool?.remaining_cards
  const personal = typeof mine === 'number' && Number.isSafeInteger(mine) && mine >= 0
  const grant = trainingCapacity(me, initialDraft).needsGrant
  return <section className="desk-panel desk-compute">
    <header><h2>{title}</h2>
      {enabled ? <Link to="/training">全部任务<ChevronRight /></Link> : <Link to="/resources">集群资源<ChevronRight /></Link>}
    </header>
    <div className="desk-capacity">
      <div className="desk-availability">
        <Link to="/grants">
          <span>个人可用</span>
          <div className="desk-figure">{!open ? '未开放' : personal ? <><strong>{mine}</strong> 张</> : '待确认'}</div>
        </Link>
        <Link to="/resources">
          <span>集群空闲</span>
          <div className="desk-figure">{open ? known ? <><strong>{free}</strong> / {total} 张</> : '暂未获取' : '未开放'}</div>
        </Link>
      </div>
      {open && enabled && !active && !jobs.error && jobs.data ?
        <Link className="btn btn-secondary" to={grant && !saved ? trainingRequest() : '/training/new'}>
          {saved ? <><Pencil />继续填写</> : <><Plus />{grant ? '申请 GPU' : '新建任务'}</>}
        </Link> : null}
    </div>
    {jobs.error && enabled ? <Retry onRetry={jobs.reload}>任务状态暂不可用</Retry> : recent ? (
      <Link className="desk-row desk-current" to={'/training/' + recent.id}>
        <span className="desk-row-text"><strong>{displayProject(recent.spec)} / {recent.spec.script}</strong>
          <small>{formatDateTime(recent.created_at)}</small>
        </span>
        <span className={'desk-state is-' + recent.status}>{trainingStatus[recent.status]}</span><ChevronRight className="desk-next" />
      </Link>
    ) : enabled ? <p className="desk-note">提交后可关闭工作区，任务结束自动释放显卡。</p> : null}
  </section>
}

function AcademicDesk({ me, files = false }: { me: Me, files?: boolean }) {
  const cloud = cloudDriveConfig()
  if (!cloud.enabled) return <Alert tone="warning">网盘入口暂时关闭</Alert>
  const role = me.subject.academic_role
  const teacher = role === 'teacher' || role === 'both'
  return <section className="desk-panel desk-files">
    <header><h2>论文归档</h2></header>
    <div className="desk-shortcuts academic-links">
      {teacher && <>
        <a href={paperUrl(cloud, 'review')} target="_blank" rel="noopener noreferrer"><ClipboardCheck />待我审核<ArrowUpRight /></a>
        <a href={paperUrl(cloud, 'students')} target="_blank" rel="noopener noreferrer"><Users />我的学生<ArrowUpRight /></a>
      </>}
      {role !== 'teacher' && <a href={paperUrl(cloud, role ? 'mine' : 'papers')} target="_blank" rel="noopener noreferrer">
        <FileText />{role ? '我的论文' : '打开论文归档'}<ArrowUpRight />
      </a>}
      {files && <a href={cloudFilesUrl(cloud)} target="_blank" rel="noopener noreferrer"><FolderOpen />我的文件<ArrowUpRight /></a>}
    </div>
  </section>
}

function Files() {
  const { me } = usePortal()
  const { access } = useStorageAccess()
  const exchange = hasCloudExchange(access)
  const cloud = cloudDriveConfig()
  if (!cloud.enabled) return null
  return <section className="desk-panel desk-files">
    <header><h2>Nextcloud 网盘</h2></header>
    <div className={exchange || hasProjectViews(access) ? "desk-shortcuts desk-shortcuts-paired" : "desk-shortcuts"}>
      <a href={cloudFilesUrl(cloud)} aria-label="打开 Nextcloud 网盘" target="_blank" rel="noopener noreferrer"><FolderOpen />我的文件<ArrowUpRight /></a>
      {hasProjectViews(access) && personalFolderUrl(cloud, 'projects') && <a href={personalFolderUrl(cloud, 'projects')} target="_blank" rel="noopener noreferrer"><FolderOpen />我的项目<ArrowUpRight /></a>}
      {exchange && <a href={cloudFilesUrl(cloud, true)} target="_blank" rel="noopener noreferrer"><FolderSync />我的实验文件<ArrowUpRight /></a>}
      {(me?.subject.academic_role !== 'teacher' || me?.subject.is_admin) && (cloud.libraryEnabled ? <>
        <a href={cloud.datasetsUrl} aria-label="打开公共数据集" target="_blank" rel="noopener noreferrer"><Database />公共数据集<ArrowUpRight /></a>
        <a href={cloud.modelsUrl} aria-label="打开公共模型" target="_blank" rel="noopener noreferrer"><Boxes />公共模型<ArrowUpRight /></a>
      </> : <p className="desk-note">公共库直达入口已关闭。可在 Nextcloud 网盘内浏览有权限的目录。</p>)}
      {me?.subject.academic_role === 'student' && <a href={paperUrl(cloud, 'mine')} target="_blank" rel="noopener noreferrer"><FileText />我的论文<ArrowUpRight /></a>}
    </div>
  </section>
}

function Disk({ me }: { me: Me }) {
  const { disk_usage: disk, quota }: Home = me.home
  const capacity = quota.hard_limit_bytes ?? me.usage.limits.home_bytes
  return <Link to="/storage" className="desk-panel desk-disk">
    <span className="desk-glyph"><HardDrive /></span>
    <span className="desk-row-text"><strong>工作区个人盘</strong>
      <PersonalDiskUsage compact disk={disk} capacity={capacity} />
    </span>
    <ChevronRight className="desk-next" />
  </Link>
}

function PendingSetup({ me }: { me: Me }) {
  const { username } = me.subject
  const failed = me.home.status === 'FAILED'
  const waiting = me.home.status === 'NOT_CONFIGURED'
  const cloud = cloudDriveConfig()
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
    {cloud.enabled && <a className="welcome-cloud" href={cloudFilesUrl(cloud)} target="_blank" rel="noopener noreferrer">
      <FolderOpen aria-hidden />打开 Nextcloud 网盘<ArrowUpRight aria-hidden />
    </a>}
  </section>
}

export function OverviewPage() {
  const { me } = usePortal()
  useVisibleMeRefresh()
  if (!me) return null
  const { subject, usage, home, grants, pools } = me
  const closed = cpuCreationBlocker(me, pools.find(p => p.id === 'cpu'))
  const ready = home.status === 'READY' && home.quota.configured
  const active = subject.status === 'active'
  const teacher = subject.academic_role === 'teacher' || subject.academic_role === 'both'
  if (teacher && awaitingFirstHome(me) && home.status === 'NOT_CONFIGURED') {
    return <div className="desk teacher-desk">
      <PageHeader title="导师工作台" />
      <AcademicDesk me={me} files />
    </div>
  }
  if (awaitingFirstHome(me)) {
    return <div className="desk">
      <PageHeader title={copy.overview.title} actions={
        <button type="button" className="btn btn-secondary" onClick={refreshPortalData}><RefreshCw />刷新状态</button>
      } />
      <PendingSetup me={me} />
      {subject.academic_role && cloudDriveConfig().enabled && <AcademicDesk me={me} />}
    </div>
  }
  const current = grants.filter(g => ['ACTIVE', 'SCHEDULED'].includes(g.state) && Date.parse(g.valid_until) > Date.now())
  return <div className="desk">
    <PageHeader title={copy.overview.title} actions={<>
      <button className="btn btn-ghost icon-button" type="button" title="刷新" aria-label="刷新" onClick={refreshPortalData}><RefreshCw /></button>
      {!closed ? <Link className="btn btn-primary" to="/workspaces/new?pool=cpu"><Plus />新建工作区</Link> : null}
    </>} />
    {!active ? <Alert tone="danger" title={copy.overview.suspendedTitle}>{copy.overview.suspendedBody}</Alert> : null}
    {!ready ? <HomeCard home={home} limitBytes={usage.limits.home_bytes} isAdmin={subject.is_admin} /> :
      closed && active ? <Alert tone="warning">{closed}</Alert> : null}
    <div className="desk-grid">
      <div className="desk-col">
        {active ? <><Work /><Compute me={me} /></> : null}
      </div>
      <div className="desk-col">
        <AccountBudget usage={usage} premium={!!pools.find(p => p.id === 'gpu-premium')?.open} />
        {ready ? <Disk me={me} /> : null}
        {current.length ? <section className="desk-panel desk-grants">
          <header><h2>临时授权</h2><Link to="/grants">全部授权<ChevronRight /></Link></header>
          {current.slice(0, 3).map(g => <div key={g.id}><strong>{poolLabel(g.spec.pool)}</strong>
            <p className="desk-note">{g.state === 'SCHEDULED' ? formatDateTime(g.valid_from) + ' 生效' : formatDateTime(g.valid_until) + ' 到期'}</p>
          </div>)}
        </section> : null}
        <details className="desk-account">
          <summary>{copy.overview.accountDetails}</summary>
          <p>{subject.display_name || subject.username} · {tierLabel(subject.tier)}</p>
          {subject.tier === 'advanced' && !subject.is_admin ? <p>{copy.overview.allPoolTitle}</p> : null}
          <p>{copy.overview.stableId}</p>
          <code>{subject.coder_user_id}</code> <CopyButton value={subject.coder_user_id} />
        </details>
      </div>
      {active && teacher && cloudDriveConfig().enabled && <AcademicDesk me={me} />}
      <Files />
    </div>
  </div>
}
