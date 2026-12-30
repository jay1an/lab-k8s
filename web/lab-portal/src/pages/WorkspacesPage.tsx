import { isCpuTemplate, isGpuTemplate, workspaceGpuLabel, workspaceTemplate } from '../lib/workspaceHardware'
import { useEffect, useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { ArrowUpRight, ChevronDown, Cpu, Monitor, Plus, RefreshCw, Search, SquareTerminal, X } from 'lucide-react'
import type { Connection, WorkspaceSummary } from '../api/resources-types'
import { savedPlan, type Snapshot } from '../api/coderWorkspaces'
import { InstallNotice } from '../portal/ProjectInstall'
import { usePortal } from '../portal/PortalProvider'
import { Alert, EmptyState, ErrorState, PageHeader, Skeleton } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { WorkspaceRuntime } from '../components/WorkspaceRuntime'
import { WorkspaceGpuLease } from '../components/WorkspaceGpuLease'
import { WorkspaceAction } from '../components/WorkspaceAction'
import { WorkspaceNotice, WorkspaceSchedule } from '../components/WorkspaceSchedule'
import { useWorkspaceConnections } from '../hooks/useWorkspaceConnections'
import { useWorkspaceList } from '../hooks/useWorkspaceList'
import { useAsync } from '../hooks/useAsync'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { formatResourceBytes, formatDateTime } from '../lib/format'
import { safeCoderHref } from '../lib/safeLink'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import { agentStatusZh, connectionKindZh, connectionStatusZh, copy, reasonZh, workspaceStatusZh } from '../i18n/zh'
import './workspaces.css'

type Filter = 'all' | 'running' | 'stopped' | 'other'

export function WorkspacesPage() {
  const { me } = usePortal()
  useVisibleMeRefresh()
  const [params, setParams] = useSearchParams()
  const selected = params.get('selected') || ''
  const location = useLocation()
  const list = useWorkspaceList(selected, !!selected && location.state?.creating === selected)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [expanded, setExpanded] = useState<string | null>(null)
  const showId = expanded ?? selected
  const many = list.items.length > 4 || list.loadMore
  const needle = query.trim().toLowerCase()
  const active = list.items.filter(({ row }) => row.status === 'running').length
  const stopped = list.items.filter(({ row }) => row.status === 'stopped').length
  const other = list.items.length - active - stopped
  const visible = list.items.filter(({ row }) => {
    if (many && !row.name.toLowerCase().includes(needle)) return false
    if (!many || filter === 'all') return true
    return filter === 'other' ? !['running', 'stopped'].includes(row.status) : row.status === filter
  })
  const focus = (id: string) => {
    setExpanded(id)
    if (selected && selected !== id) {
      const next = new URLSearchParams(params)
      next.delete('selected')
      setParams(next, { replace: true })
    }
  }
  const changed = (id: string) => {
    setFilter('all')
    setQuery('')
    focus(id)
    list.changed(id)
  }
  const ready = me?.subject.status === 'active' && me.home?.status === 'READY' && me.home.quota.configured
  const filters: Array<[Filter, string, number]> = [
    ['all', '全部', list.items.length], ['running', '运行中', active], ['stopped', '已停止', stopped], ['other', '其他', other],
  ]
  return <div className="ws">
    <PageHeader title={copy.workspaces.title} actions={<>
      <button type="button" aria-label="刷新" title="刷新" className="btn btn-ghost icon-button" onClick={list.refresh} disabled={list.loading}>
        <RefreshCw className={list.loading ? 'spinning' : ''} />
      </button>
      {ready && <Link className="btn btn-primary" to="/workspaces/new"><Plus />新建工作区</Link>}
    </>} />
    {selected && location.state?.creating === selected && location.state?.scheduleUnconfirmed &&
      !list.items.some(i => i.row.id === selected && (i.snapshot?.autoStopAt || i.row.status === 'stopped')) ?
      <Alert tone="warning">工作区已创建。自动停止时间尚未确认，请在 Coder 中核对。</Alert> : null}
    {me?.home && !ready ? <Alert tone="warning" action={<Link to="/storage">查看个人盘</Link>}>
      {me.subject.status === 'active' ? '个人盘尚未就绪，暂时无法新建工作区。' : '此账号已停用。'}
    </Alert> : null}
    {list.error && !list.items.length ? <ErrorState error={list.error} onRetry={list.refresh} /> : null}
    {list.error && list.items.length ? <Alert tone="warning" action={<button className="btn btn-secondary" onClick={list.refresh}>重试</button>}>
      刷新失败，暂时显示上次的工作区状态。
    </Alert> : null}
    {list.loading && !list.items.length ? <Skeleton lines={4} /> : null}
    {!list.loading && !list.error && !list.items.length ? <EmptyState title="还没有工作区"
      hint="新建一个 CPU 工作区，开始编写代码。" /> : null}
    {many ? <div className="ws-tools">
      <div role="group" aria-label="筛选工作区">
        {filters.map(([id, label, count]) => id === 'other' && !other && filter !== id ? null :
          <button type="button" key={id} onClick={() => setFilter(id)} aria-pressed={filter === id}>{label}<span>{count}</span></button>)}
      </div>
      <label className="ws-search">
        <Search />
        <input type="search" placeholder="搜索工作区" value={query} aria-label="搜索工作区" onChange={e => setQuery(e.target.value)} />
        {query ? <button aria-label="清空搜索" className="icon-button" onClick={() => setQuery('')}><X /></button> : null}
      </label>
    </div> : null}
    {list.items.length > 0 && !visible.length ? <EmptyState title="没有符合条件的工作区"
      action={<button className="btn btn-secondary" onClick={() => { setQuery(''); setFilter('all') }}>清空筛选</button>} /> : null}
    {visible.length ? <div className="workspace-list">
      {visible.map(({ row, snapshot }) => <WorkspaceCard key={row.owner_id + row.id} row={row}
        snapshot={snapshot} open={showId === row.id} onToggle={() => focus(showId === row.id ? '' : row.id)}
        stale={!!list.error} pending={list.waiting === row.id && !['starting', 'stopping', 'failed'].includes(row.status)} changed={changed} />)}
    </div> : null}
    {list.loadMore ? <div className="form-actions">
      <button type="button" className="btn btn-secondary" disabled={list.loading} onClick={list.loadMore}>
        {list.more ? '正在加载' : '加载更多'}
      </button>
    </div> : null}
  </div>
}

function WorkspaceCard({ row, snapshot, open, onToggle, pending, changed, stale }: {
  row: WorkspaceSummary
  snapshot?: Snapshot
  open: boolean
  onToggle: () => void
  pending: boolean
  changed: (id: string) => void
  stale: boolean
}) {
  const { env, releasing } = usePortal()
  const [now, setNow] = useState(Date.now)
  const policy = resolveLinkPolicy(env?.mode)
  const coderHref = safeCoderHref(row.coder_url, policy)
  const running = row.status === 'running'
  const working = running || row.status === 'starting'
  const serving = running && row.agent_status === 'connected'
  const extra = row.extra_gpu_cards ?? row.gpu_extra_cards
  const borrowed = !!extra && extra > 0
  const totalGpu = (row.base_gpu_cards ?? 0) + (extra ?? 0)
  const gpuTemplate = isGpuTemplate(snapshot?.slug)
  const detail = row.spec ? [row.spec.cpu_millicores / 1000 + ' 核', formatResourceBytes(row.spec.memory_bytes),
    totalGpu > 0 ? workspaceGpuLabel(snapshot?.slug) + ' × ' + totalGpu : null] : [snapshot?.personal ? '个人镜像' : gpuTemplate
      ? 'GPU · ' + workspaceTemplate(snapshot?.slug)?.model : isCpuTemplate(snapshot?.slug) ? 'CPU' : snapshot?.slug]
  const used = snapshot?.lastUsed && !running ? formatDateTime(new Date(snapshot.lastUsed).toISOString()) : ''
  const description = detail.filter(Boolean).join(' · ')
  const headline = row.status === 'running' && row.agent_status !== 'connected' ?
    row.agent_status === 'disconnected' ? '连接中断' : '正在连接' : workspaceStatusZh(row.status)
  const old = !snapshot?.personal && (!!row.template_outdated || !!snapshot?.outdated)
  useEffect(() => {
    if (!borrowed) return
    const timer = window.setInterval(() => setNow(Date.now()), 10000)
    return () => clearInterval(timer)
  }, [borrowed])
  return <article className={'workspace-card' + (open ? ' expanded' : '')}>
    <header className="workspace-head">
      <button className="ws-identity" type="button" aria-expanded={open} aria-controls={'ws-' + row.id} onClick={onToggle}>
        <span className={'desk-glyph' + (serving ? ' active' : '')}>{gpuTemplate || totalGpu ? <Cpu /> : <SquareTerminal />}</span>
        <span><strong>{row.name}</strong>
          {(description || used) && <small>{description}{used && <>
            <span className="ws-long-date"> · 上次使用 {used}</span>
            <span className="ws-short-date"> · {used.split(' ')[0]}</span>
          </>}</small>}
          {row.status === 'stopped' && releasing?.includes(row.id) && <small role="status">正在核对额度…</small>}
          {snapshot?.autoStopAt && <small className="ws-deadline">预计停止 {formatDateTime(snapshot.autoStopAt)}</small>}
        </span>
      </button>
      <div className="workspace-badges">
        <span className={'desk-state is-' + (running && !serving ? 'starting' : row.status)}>{headline}</span>
      </div>
      <div className="workspace-actions">
        {pending && !working && row.status !== 'stopping' ? <span role="status" className="muted small">已提交</span> : null}
        {!pending && !stale && snapshot ? <WorkspaceAction key={snapshot.build} row={snapshot} changed={changed} coderHref={coderHref} /> : null}
        <button type="button" className={'btn btn-small ' + (serving && !open ? 'btn-primary' : 'btn-ghost')}
          aria-controls={'ws-' + row.id} onClick={onToggle} aria-expanded={open}
          aria-label={open ? copy.workspaces.hideConnections : copy.workspaces.showConnections}>
          {open ? '收起' : serving ? '连接' : '详情'}<ChevronDown />
        </button>
        {coderHref ? <a className="btn btn-ghost ws-coder" aria-label={copy.workspaces.openCoder} title={copy.workspaces.openCoder}
          href={coderHref} target="_blank" rel="noopener noreferrer"><ArrowUpRight /></a> : null}
      </div>
    </header>
    {open && !stale && <InstallNotice workspace={row.id} />}
    {!pending && !stale && snapshot && (snapshot.autoStopAt || row.gpu_release_suggested) &&
      <WorkspaceNotice key={snapshot.build + (snapshot.autoStopAt ?? '')} row={snapshot} suggestRelease={row.gpu_release_suggested} />}
    {borrowed && working ? <WorkspaceGpuLease baseCards={row.base_gpu_cards} extraCards={extra}
      extraValidUntil={row.extra_valid_until ?? row.gpu_extra_valid_until ?? null}
      extraState={row.extra_state ?? (row.gpu_scope === 'tier_extra' ? 'active' : null)} coderHref={coderHref} now={now} /> : null}
    {open ? <div className="connections" id={'ws-' + row.id}>
      {old && (running || !snapshot?.canChange) ? <p className="ws-version">
        有新模板。{running ? '保存进度后可停止工作区，再更新并启动。' : '可在 Coder 中查看版本。'}
      </p> : null}
      {row.status === 'failed' && coderHref ? <p className="ws-version danger-text">工作区操作失败。
        <a href={coderHref} target="_blank" rel="noopener noreferrer">在 Coder 中查看日志</a>
      </p> : null}
      {!stale && !pending && row.status === 'stopped' ? <Stored snapshot={snapshot} /> : null}
      {!stale && !pending && working && !serving ? <p className="muted small" role="status">正在等待工作区连接…</p> : null}
      {!stale && !pending && serving ? <Access key={[row.id, row.status, row.agent_status, snapshot?.build].join('-')} row={row} /> : null}
      {pending ? <p className="muted small" role="status">操作已提交，正在确认状态…</p> : null}
      <div className="ws-trace">
        {working && <span>{agentStatusZh(row.agent_status)}</span>}
        <span>更新于 {formatDateTime(row.observed_at)}</span>
        {coderHref && <a href={coderHref} target="_blank" rel="noopener noreferrer">在 Coder 中管理 <ArrowUpRight /></a>}
      </div>
    </div> : null}
  </article>
}

function Stored({ snapshot }: { snapshot?: Snapshot }) {
  const { api, me } = usePortal()
  const owner = me?.subject.coder_user_id ?? ''
  const { data, error, loading } = useAsync(() => snapshot ? savedPlan(api, owner, snapshot) : Promise.resolve(null),
    [api, owner, snapshot?.build], snapshot?.build)
  if (loading) return <Skeleton lines={1} />
  if (error || !data) return <p className="muted small">工作区已停止，启动后可连接。</p>
  const environment = data.personalId ? '个人镜像'
    : snapshot?.environmentLabels?.get(data.environment) ?? (data.count ? 'GPU' : 'CPU')
  return <dl className="ws-stored">
    <div><dt>基础环境</dt><dd>{environment}</dd></div>
    <div><dt>CPU</dt><dd>{data.cpu} 核</dd></div>
    <div><dt>内存</dt><dd>{data.memory} GiB</dd></div>
    {data.count > 0 ? <div><dt>GPU</dt><dd>{workspaceGpuLabel(snapshot?.slug)} × {data.count}</dd></div> : null}
    <div><dt>计算节点</dt><dd>{data.host === 'auto' ? '自动分配' : data.host}</dd></div>
    {data.count > 0 && snapshot && <WorkspaceSchedule key={snapshot.build} row={snapshot} />}
  </dl>
}

// The key resets this subtree on a status, owner or build change. Late reads cannot revive old links.
function Access({ row }: { row: WorkspaceSummary }) {
  const { api, env } = usePortal()
  const policy = resolveLinkPolicy(env?.mode)
  const connection = useWorkspaceConnections(row)
  const runtime = useAsync(async () => {
    if (!api.getWorkspaceUsage) return null
    const value = await api.getWorkspaceUsage(row.id)
    if (value.workspace_id !== row.id || (value.owner_id && value.owner_id !== row.owner_id)) throw new Error('workspace changed')
    return value
  }, [api, row.id, row.owner_id])
  useEffect(() => {
    const resume = () => {
      if (document.visibilityState === 'visible') runtime.reload()
    }
    const timer = window.setInterval(resume, 15000)
    document.addEventListener('visibilitychange', resume)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', resume)
    }
  }, [runtime.reload])
  return <>
    <div className="ws-access-head">
      <h4>{copy.workspaces.connectionsTitle}</h4>
      {connection.data && !connection.error ? <button type="button" className="btn btn-ghost btn-small"
        disabled={connection.loading} onClick={connection.reload}><RefreshCw />重新读取</button> : null}
    </div>
    {connection.error ? <ErrorState error={connection.error} compact onRetry={connection.reload} /> :
      connection.loading ? <Skeleton lines={2} /> :
      connection.current ? <ul className="connection-list">
        {connection.current.items.map(item => <ConnectionRow key={item.kind} item={item} policy={policy}
          enabled={row.status === 'running' && row.agent_status === 'connected'} />)}
      </ul> : <p className="muted">连接信息已过期，请重新读取。</p>}
    <WorkspaceRuntime runtime={runtime.data} error={runtime.error} loading={runtime.loading} outdated={!!row.template_outdated} />
  </>
}

function ConnectionRow({ item, policy, enabled }: { item: Connection; policy: ReturnType<typeof resolveLinkPolicy>; enabled: boolean }) {
  const href = item.href && safeCoderHref(item.href, policy)
  const unsafe = !!item.href && !href
  const hint = item.kind === 'ports' ? '在 Coder 中打开 Ports。' : item.kind === 'vscode_desktop' ? '在 Coder 中选择 VS Code Desktop。' : null
  const reason = item.access_mode === 'coder_handoff' && hint ? hint : reasonZh(item.reason_code)
  let action
  if (unsafe) {
    action = <span className="connection-note danger-text">{copy.workspaces.unsafe}</span>
  } else if (enabled && item.status === 'ready' && item.kind === 'ssh' && item.access_mode === 'instruction' && item.command) {
    action = <CopyButton value={item.command} label={copy.workspaces.copySsh} copiedLabel={copy.workspaces.sshCopied} />
  } else if (enabled && item.status === 'ready' && item.access_mode === 'direct' && href) {
    action = <a className="btn btn-small btn-secondary" href={href} target="_blank" rel="noopener noreferrer">{copy.workspaces.open}<ArrowUpRight /></a>
  } else if (enabled && item.status === 'handoff' && item.access_mode === 'coder_handoff' && href) {
    action = <a className="btn btn-small btn-ghost" href={href} target="_blank" rel="noopener noreferrer">{copy.workspaces.handoff}<ArrowUpRight /></a>
  } else {
    action = <button type="button" className="btn btn-small btn-ghost" disabled>
      {!enabled && ['ready', 'handoff'].includes(item.status) ? '暂不可用' : connectionStatusZh(item.status)}
    </button>
  }
  return <li className="connection-row">
    <div className="connection-main">
      <strong>{item.kind === 'terminal' ? <SquareTerminal /> : <Monitor />}{connectionKindZh(item.kind)}</strong>
      {reason && item.status !== 'stopped' && !unsafe ? <p className="connection-note muted">{reason}</p> : null}
    </div>
    <div className="connection-action">{action}</div>
  </li>
}
