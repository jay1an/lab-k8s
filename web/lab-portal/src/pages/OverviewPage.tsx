import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowUpRight, Boxes, ChevronRight, Database, FolderOpen, HardDrive, Plus, RefreshCw,
  SquareTerminal, Terminal, TriangleAlert,
} from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useAsync } from '../hooks/useAsync'
import { r15Client } from '../api/r15-adapter'
import type { Home, Me, UsageView } from '../api/types'
import { isRunningJob, trainingStatus } from '../api/training'
import type { WorkspaceSummary } from '../api/resources-types'
import { quotaRows } from '../components/QuotaGrid'
import { HomeCard } from '../components/HomeCard'
import { CopyButton } from '../components/CopyButton'
import { Alert, PageHeader, Skeleton } from '../components/ui'
import { formatBytes, formatDateTime, poolLabel, tierLabel } from '../lib/format'
import { refreshPortalData } from '../lib/refresh'
import { copy, workspaceStatusZh } from '../i18n/zh'
import { cpuCreationBlocker } from '../lib/pool_access'
import { cloudDriveConfig } from '../lib/cloudDrive'
import './overview.css'

const standard = '/requests/new?pool=gpu-standard'

function Retry({ onRetry, children }: { onRetry: () => void; children: string }) {
  return <div className="desk-empty" role="status"><TriangleAlert aria-hidden="true" /> {children}
    <button className="btn btn-small btn-secondary" onClick={onRetry}>重试</button>
  </div>
}

function AccountBudget({ usage, premium }: { usage: UsageView; premium: boolean }) {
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
    <p className="desk-note">已占用 / 个人上限</p>
  </section>
}

function workRank(ws: WorkspaceSummary) {
  return ws.status === 'running' ? 0 : ws.status === 'starting' || ws.status === 'stopping' ? 1 : ws.status === 'failed' ? 2 : 3
}

function Work({ me }: { me: Me }) {
  const { api } = usePortal()
  const id = me.subject.coder_user_id
  const list = useAsync(() => api.listMyWorkspaces({ limit: 20 }), [api, id], id)
  const all = (list.data?.items ?? []).filter(w => w.owner_id === id && w.status !== 'deleted')
  const items = all.sort((a, b) => workRank(a) - workRank(b)).slice(0, 4)
  const changing = items.some(w => workRank(w) === 1)
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === 'visible') list.reload() }
    const timer = window.setInterval(refresh, changing ? 5000 : 30000)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [list.reload, changing])
  return <section className="desk-panel desk-work">
    <header><h2>我的工作区</h2><Link to="/workspaces">全部工作区<ChevronRight /></Link></header>
    {list.error ? <Retry onRetry={list.reload}>暂时无法读取工作区</Retry> :
      !list.data ? <Skeleton lines={3} /> :
      items.length ? <div className="desk-lines">
        {items.map(ws => {
          const item: WorkspaceSummary = ws
          const spec = item.spec
          const status = workspaceStatusZh(ws.status)
          return <Link key={ws.id} className="desk-row" to={'/workspaces?selected=' + encodeURIComponent(ws.id)}>
            <span className={'desk-glyph ' + (ws.status === 'running' ? 'active' : '')}><SquareTerminal /></span>
            <span className="desk-row-text"><strong>{ws.name}</strong>
              {spec ? <small>{spec.cpu_millicores / 1000} 核 · {formatBytes(spec.memory_bytes)}{item.base_gpu_cards ? ' · GPU × ' + item.base_gpu_cards : ''}</small> : null}
            </span>
            <span className={'desk-state is-' + ws.status}>{status}</span>
            <ChevronRight className="desk-next" />
          </Link>
        })}
      </div> : <div className="desk-empty"><Terminal aria-hidden="true" />还没有工作区</div>}
  </section>
}

function Compute({ me }: { me: Me }) {
  const { api } = usePortal()
  const { enabled } = useTrainingAccess()
  const id = me.subject.coder_user_id
  const cards = useAsync(() => r15Client(api).listGPUTypes(), [api, id], id)
  const jobs = useAsync(() => enabled ? api.listTrainingJobs!() : Promise.resolve(null), [api, enabled, id], id)
  const active = enabled && !jobs.error ? jobs.data?.items.find(isRunningJob) : undefined
  const recent = active ?? (enabled && !jobs.error ? jobs.data?.items[0] : undefined)
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState !== 'visible') return
      cards.reload()
      if (enabled) jobs.reload()
    }
    const timer = window.setInterval(refresh, active ? 7000 : 30000)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [active?.id, cards.reload, enabled, jobs.reload])
  const tier = cards.error ? undefined : cards.data?.tiers?.standard
  const total = tier?.total ?? -1
  const free = tier?.available ?? -1
  const known = tier?.capacity_known && Number.isInteger(total) && total > 0 && Number.isInteger(free) && free >= 0 && free <= total
  const open = me.pools.find(p => p.id === 'gpu-standard')?.open
  const title = enabled ? 'GPU 任务' : '集群 GPU'
  return <section className="desk-panel desk-compute">
    <header><h2>{title}</h2>
      {enabled ? <Link to="/training">全部任务<ChevronRight /></Link> : <Link to="/resources">集群资源<ChevronRight /></Link>}
    </header>
    <div className="desk-capacity">
      <Link className="desk-capacity-link" to="/resources">
        <div>
          <span>标准 GPU · 集群可用</span>
          <div className="desk-figure">{open ? known ? <><strong>{free}</strong> / {total} 张</> : '暂未获取' : '未开放'}</div>
        </div>
        {open && known && total <= 12 ? <div className="card-slots" aria-hidden="true">
          {Array.from({ length: total }, (_, i) => <svg key={i} className={i < free ? 'free' : ''} viewBox="0 0 30 52" fill="none">
            <path d="M8 46v4h5v-4m3 0v4h7v-4" stroke="currentColor" strokeWidth="1.4" />
            <rect x="1.5" y="2" width="27" height="44" rx="4" fill="currentColor" fillOpacity=".1" stroke="currentColor" strokeWidth="1.5" />
            {[9, 13, 17, 21, 25, 29].map(y => <path key={y} d={'M8 ' + y + 'h14'} stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />)}
            <circle cx="21" cy="38.5" r="2" fill="currentColor" />
          </svg>)}
        </div> : null}
      </Link>
      {open && enabled && !active ? <Link className="btn btn-secondary" to="/training/new"><Plus />新建任务</Link> : null}
    </div>
    {jobs.error && enabled ? <Retry onRetry={jobs.reload}>任务状态暂不可用</Retry> : recent ? (
      <Link className="desk-row desk-current" to={'/training/' + recent.id}>
        <span className="desk-row-text"><strong>{recent.spec.project} / {recent.spec.script}</strong>
          <small>{formatDateTime(recent.created_at)}</small>
        </span>
        <span className={'desk-state is-' + recent.status}>{trainingStatus[recent.status]}</span><ChevronRight className="desk-next" />
      </Link>
    ) : enabled ? <p className="desk-note">任务独立运行，结束后自动释放显卡。</p> : null}
  </section>
}

function Files() {
  const cloud = cloudDriveConfig()
  if (!cloud.enabled) return null
  return <section className="desk-panel desk-files">
    <header><h2>Nextcloud 网盘</h2></header>
    <div className="desk-shortcuts">
      <a href={cloud.url} aria-label="打开 Nextcloud 网盘" target="_blank" rel="noopener noreferrer"><FolderOpen />我的文件<ArrowUpRight /></a>
      {cloud.libraryEnabled ? <>
        <a href={cloud.datasetsUrl} aria-label="打开公共数据集" target="_blank" rel="noopener noreferrer"><Database />公共数据集<ArrowUpRight /></a>
        <a href={cloud.modelsUrl} aria-label="打开公共模型" target="_blank" rel="noopener noreferrer"><Boxes />公共模型<ArrowUpRight /></a>
      </> : <p className="desk-note">公共库直达入口已关闭。可在 Nextcloud 网盘内浏览有权限的目录。</p>}
    </div>
  </section>
}

function Disk({ me }: { me: Me }) {
  const { disk_usage: disk, quota }: Home = me.home
  const current = disk?.status === 'fresh' && disk.used_bytes != null
  const capacity = formatBytes(quota.hard_limit_bytes ?? me.usage.limits.home_bytes)
  return <Link to="/storage" className="desk-panel desk-disk">
    <span className="desk-glyph"><HardDrive /></span>
    <span className="desk-row-text"><strong>工作区个人盘</strong>
      <small>{current ? formatBytes(disk.used_bytes) + ' / ' + capacity : '容量 ' + capacity}</small>
    </span>
    <ChevronRight className="desk-next" />
  </Link>
}

export function OverviewPage() {
  const { me } = usePortal()
  useVisibleMeRefresh()
  if (!me) return null
  const { subject, usage, home, grants, pools } = me
  const closed = cpuCreationBlocker(me, pools.find(p => p.id === 'cpu'))
  const ready = home.status === 'READY' && home.quota.configured
  const active = subject.status === 'active'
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
        {active ? <><Work me={me} /><Compute me={me} /></> : null}
        <Files />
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
    </div>
  </div>
}
