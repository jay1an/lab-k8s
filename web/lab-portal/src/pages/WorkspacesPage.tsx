import { useCallback, useEffect, useRef, useState } from 'react'
import type { Connection, WorkspaceConnections, WorkspaceSummary } from '../api/resources-types'
import { ApiError } from '../api/client'
import { usePortal } from '../portal/PortalProvider'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import type { Tone } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { WorkspaceRuntime } from '../components/WorkspaceRuntime'
import { WorkspaceGpuLease } from '../components/WorkspaceGpuLease'
import type { WorkspaceRuntimeUsage } from '../api/runtime'
import { formatBytes, formatDateTime } from '../lib/format'
import { safeCoderHref } from '../lib/safeLink'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import {
  accessModeZh,
  agentStatusZh,
  connectionDescZh,
  connectionKindZh,
  connectionStatusZh,
  copy,
  reasonZh,
  workspaceStatusZh,
} from '../i18n/zh'

const CONNECTION_TTL_MS = 60_000
const PAGE_SIZE = 20

function workspaceTone(status: WorkspaceSummary['status']): Tone {
  switch (status) {
    case 'running':
      return 'success'
    case 'starting':
    case 'stopping':
      return 'info'
    case 'failed':
      return 'danger'
    case 'stopped':
    case 'deleting':
    case 'deleted':
      return 'neutral'
    default:
      return 'warning'
  }
}

function agentTone(status: WorkspaceSummary['agent_status']): Tone {
  switch (status) {
    case 'connected':
      return 'success'
    case 'connecting':
      return 'info'
    case 'disconnected':
      return 'danger'
    default:
      return 'neutral'
  }
}

function connectionTone(status: Connection['status']): Tone {
  switch (status) {
    case 'ready':
      return 'success'
    case 'handoff':
    case 'starting':
      return 'info'
    case 'stopped':
      return 'neutral'
    case 'not_configured':
      return 'warning'
    default:
      return 'danger'
  }
}

function isAuthFailure(reason: unknown): boolean {
  return reason instanceof ApiError && (reason.status === 401 || reason.status === 403)
}

export function WorkspacesPage() {
  const { api, me, env } = usePortal()
  const policy = resolveLinkPolicy(env?.mode)
  const accountId = me?.subject.coder_user_id ?? null
  const [items, setItems] = useState<WorkspaceSummary[]>([])
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const generation = useRef(0)

  const loadFirst = useCallback(async () => {
    const current = ++generation.current
    setLoading(true)
    setError(null)
    try {
      const page = await api.listMyWorkspaces({ limit: PAGE_SIZE })
      if (current !== generation.current) return
      setItems(page.items)
      setNextCursor(page.next_cursor)
    } catch (reason) {
      if (current !== generation.current) return
      if (isAuthFailure(reason)) {
        setItems([])
        setNextCursor(null)
      }
      setError(reason)
    } finally {
      if (current === generation.current) setLoading(false)
    }
  }, [api])

  const loadMore = useCallback(async () => {
    if (!nextCursor || loadingMore) return
    const current = generation.current
    setLoadingMore(true)
    setError(null)
    try {
      const page = await api.listMyWorkspaces({ limit: PAGE_SIZE, cursor: nextCursor })
      if (current !== generation.current) return
      setItems((currentItems) => {
        const seen = new Set(currentItems.map((item) => item.id))
        return [...currentItems, ...page.items.filter((item) => !seen.has(item.id))]
      })
      setNextCursor(page.next_cursor)
    } catch (reason) {
      if (current !== generation.current) return
      if (isAuthFailure(reason)) {
        generation.current += 1
        setItems([])
        setNextCursor(null)
      }
      setError(reason)
    } finally {
      setLoadingMore(false)
    }
  }, [api, nextCursor, loadingMore])

  useEffect(() => {
    generation.current += 1
    setItems([])
    setNextCursor(null)
    setError(null)
    void loadFirst()
    return () => {
      generation.current += 1
    }
  }, [accountId, loadFirst])

  return (
    <>
      <PageHeader
        title={copy.workspaces.title}
        description={copy.workspaces.subtitle}
        actions={
          <button type="button" className="btn btn-ghost" onClick={() => void loadFirst()} disabled={loading}>
            {loading ? copy.common.loading : copy.workspaces.refresh}
          </button>
        }
      />

      <Alert tone="info" title="连接由 Coder 提供">
        仅当服务端确认可用并通过安全检查时才显示入口。{copy.workspaces.agentExplainer}{copy.workspaces.coderLanguage}
      </Alert>

      {Boolean(me) && me?.home?.status !== 'READY' ? (
        <Alert tone="warning" title={copy.workspaces.homeBlockedTitle}>
          {copy.workspaces.homeBlockedBody}
        </Alert>
      ) : null}

      <Section title={copy.workspaces.listTitle} description={copy.workspaces.listDesc}>
        {loading && items.length === 0 ? <Skeleton lines={4} /> : null}
        {error && items.length === 0 ? <ErrorState error={error} onRetry={() => void loadFirst()} /> : null}
        {error && items.length > 0 ? (
          <Alert tone="warning" title={copy.errors.loadFailed}>
            当前显示上次成功读取的列表；重新刷新以获得最新状态。
          </Alert>
        ) : null}
        {!loading && !error && items.length === 0 ? (
          <EmptyState
            title={copy.workspaces.empty}
            hint={copy.workspaces.emptyHint}
            action={
              <a className="btn btn-secondary" href="/workspaces">
                {copy.workspaces.openCoder}
              </a>
            }
          />
        ) : null}
        {items.length > 0 ? (
          <div className="workspace-list">
            {items.map((workspace) => (
              <WorkspaceCard key={workspace.id} workspace={workspace} api={api} policy={policy} />
            ))}
          </div>
        ) : null}
        {nextCursor ? (
          <div className="form-actions">
            <button type="button" className="btn btn-secondary" onClick={() => void loadMore()} disabled={loadingMore}>
              {loadingMore ? copy.common.loading : '加载更多'}
            </button>
            <span className="muted small">每次读取 {PAGE_SIZE} 个本人工作区。</span>
          </div>
        ) : null}
      </Section>
    </>
  )
}

function WorkspaceCard({
  workspace,
  api,
  policy,
}: {
  workspace: WorkspaceSummary
  api: ReturnType<typeof usePortal>['api']
  policy: ReturnType<typeof resolveLinkPolicy>
}) {
  const [open, setOpen] = useState(false)
  const [connections, setConnections] = useState<WorkspaceConnections | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [fetchedAt, setFetchedAt] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const [runtime, setRuntime] = useState<WorkspaceRuntimeUsage | null>(null)
  const [runtimeError, setRuntimeError] = useState<unknown>(null)
  const [runtimeLoading, setRuntimeLoading] = useState(false)
  const runtimeGeneration = useRef(0)
  const snapshotKey = `${workspace.status}|${workspace.agent_status}|${workspace.owner_id}|${workspace.observed_at}`

  // 列表状态/Agent/归属/观测时间变化后，旧连接结果必须失效。
  useEffect(() => {
    setConnections(null)
    setError(null)
    setBusy(false)
    setFetchedAt(null)
    setOpen(false)
    setRuntime(null)
    setRuntimeError(null)
  }, [snapshotKey])

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 10_000)
    return () => window.clearInterval(timer)
  }, [])

  // 仅展开时按需读取本人工作区用量；15s 可见刷新，关闭/隐藏/换号取消。
  useEffect(() => {
    if (!open) {
      runtimeGeneration.current += 1
      setRuntime(null)
      setRuntimeError(null)
      return
    }
    if (workspace.status !== 'running' && workspace.status !== 'starting') {
      setRuntime(null)
      setRuntimeError(null)
      return
    }
    if (!api.getWorkspaceUsage) {
      setRuntimeError(new Error('not_available'))
      return
    }
    let active = true
    let requestSeq = 0
    const generation = ++runtimeGeneration.current
    const load = async () => {
      if (document.visibilityState !== 'visible') return
      const seq = ++requestSeq
      setRuntimeLoading(true)
      setRuntimeError(null)
      try {
        const data = await api.getWorkspaceUsage!(workspace.id)
        if (!active || generation !== runtimeGeneration.current || seq !== requestSeq) return
        setRuntime(data)
      } catch (reason) {
        if (!active || generation !== runtimeGeneration.current || seq !== requestSeq) return
        if (isAuthFailure(reason)) setRuntime(null)
        setRuntimeError(reason)
      } finally {
        if (active && generation === runtimeGeneration.current && seq === requestSeq) setRuntimeLoading(false)
      }
    }
    void load()
    let timer: number | null = null
    const start = () => { if (timer === null) timer = window.setInterval(() => void load(), 15_000) }
    const stop = () => { if (timer !== null) window.clearInterval(timer); timer = null }
    const onVisibility = () => { if (document.visibilityState === 'visible') { void load(); start() } else stop() }
    start()
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      active = false
      stop()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [open, api, workspace.id, workspace.status])

  const loadConnections = useCallback(async () => {
    setBusy(true)
    setError(null)
    try {
      const data = await api.getWorkspaceConnections(workspace.id)
      setConnections(data)
      setFetchedAt(Date.now())
      setOpen(true)
    } catch (reason) {
      if (isAuthFailure(reason)) {
        setConnections(null)
        setOpen(false)
      }
      setError(reason)
      setOpen(true)
    } finally {
      setBusy(false)
      setNow(Date.now())
    }
  }, [api, workspace.id])

  const toggle = () => {
    if (open) {
      setOpen(false)
      return
    }
    setOpen(true)
    if (!connections && !busy) void loadConnections()
  }

  // 以本次读取时间为缓存起点；服务端 observed_at 另行展示。
  const connectionExpired = connections !== null && fetchedAt !== null && now - fetchedAt > CONNECTION_TTL_MS
  const extraCards = workspace.extra_gpu_cards ?? workspace.gpu_extra_cards ?? null
  const extraUntilRaw = workspace.extra_valid_until ?? workspace.gpu_extra_valid_until ?? null
  const extraState = workspace.extra_state ?? (workspace.gpu_scope === 'tier_extra' ? 'active' : null)
  const extraLease = extraUntilRaw ? Date.parse(extraUntilRaw) : null
  const extraMinutes = extraLease === null || Number.isNaN(extraLease) ? null : Math.floor((extraLease - now) / 60000)
  const runtimeUnavailable = Boolean(runtimeError) || runtime?.status === 'unavailable' || runtime?.cpu.status === 'unavailable'
  const coderHref = safeCoderHref(workspace.coder_url, policy)

  return (
    <article className="workspace-card">
      <header className="workspace-head">
        <div>
          <h3>{workspace.name}</h3>
          <p className="muted small">
            {workspace.owner_name} · {workspace.id.slice(0, 8)}…
          </p>
        </div>
        <div className="workspace-badges">
          <Pill tone={workspaceTone(workspace.status)}>{workspaceStatusZh(workspace.status)}</Pill>
          <Pill tone={agentTone(workspace.agent_status)}>{agentStatusZh(workspace.agent_status)}</Pill>
          {extraCards != null ? <Pill tone={extraState === 'released' ? 'success' : extraState === 'expired' || extraState === 'reclaiming' ? 'danger' : 'warning'}>{extraState === 'released' ? '临时额度已释放' : extraState === 'expired' ? '临时额度已到期' : extraState === 'reclaiming' ? '到期回收中' : '依赖临时额度'}{` · ${extraCards} 张`}</Pill> : null}
        </div>
      </header>

      {extraState === 'reclaiming' ? <Alert tone="danger" title="临时额度到期回收中">工作区可能正在停止；停止完成并观测到 Pod 退出前仍计入占用。请先保存 checkpoint，不要重复操作。</Alert> : null}
      {extraState === 'released' ? <Alert tone="info" title="临时额度已释放">已归还额外卡，工作区当前按基础额度展示；个人盘与工作区定义保留。</Alert> : null}
      {extraState !== 'released' && extraLease !== null && extraMinutes !== null && extraMinutes <= 30 ? (
        <Alert tone={extraMinutes <= 5 ? 'danger' : 'warning'} title={extraMinutes <= 0 ? '临时 GPU 额度已到期' : extraMinutes <= 5 ? '临时 GPU 额度将在 5 分钟内到期' : '临时 GPU 额度将在 30 分钟内到期'}>
          请在到期前保存 checkpoint 并申请续期。到期后仅依赖临时额度的工作区可能被停止；当前自动停止默认关闭时，到期会拒绝新建/重启，运行中实例仍占用，需手动保存 checkpoint 后停止。工作区定义和个人盘保留，基础额度工作区不受影响。到期时间：{formatDateTime(extraUntilRaw!)}
        </Alert>
      ) : null}
      <WorkspaceGpuLease baseCards={workspace.base_gpu_cards} extraCards={extraCards} extraValidUntil={extraUntilRaw} extraState={extraState} coderHref={coderHref} />
      <dl className="definitions">
        <div className="definition"><dt>资源配置</dt><dd>{workspace.spec ? `${(workspace.spec.cpu_millicores / 1000).toFixed(2)} vCPU · ${formatBytes(workspace.spec.memory_bytes)}` : "未知（缺少可信证据）"}</dd></div>
      </dl>
      <p className="muted small">CPU/内存配置，不代表当前实际使用量；停止后是否占用额度以账本和最新观测为准。</p>
      {workspace.template_outdated ? (
        <Alert tone="info" title={runtimeUnavailable ? "旧模板且暂无实时采样" : "有新版本可选"}>
          {runtimeUnavailable
            ? "当前构建落后活动模板，且未返回 workspace_runtime_v1 实时采样。可信规格仍显示在下方；请在 Coder 中保存进度后自行择时更新，门户不会自动重启或替换运行中的工作区。"
            : "当前工作区使用旧模板；需要的更新会由管理员提供入口。请自行保存 checkpoint 后择时停止并更新，门户不会自动重启或替换运行中的工作区。"}
          {coderHref ? <a className="btn btn-small btn-ghost" href={coderHref} target="_blank" rel="noopener noreferrer">打开 Coder 安全入口</a> : null}
        </Alert>
      ) : null}
      <p className="muted small">{copy.workspaces.observed(formatDateTime(workspace.observed_at))}</p>

      <div className="workspace-actions">
        <button type="button" className="btn btn-secondary" onClick={toggle} aria-expanded={open}>
          {open ? copy.workspaces.hideConnections : copy.workspaces.showConnections}
        </button>
        {coderHref ? (
          <a className="btn btn-ghost" href={coderHref} target="_blank" rel="noopener noreferrer">
            {copy.workspaces.openCoder}
          </a>
        ) : null}
        {open && connections ? (
          <button type="button" className="btn btn-ghost" onClick={() => void loadConnections()} disabled={busy}>
            {busy ? copy.common.loading : '重新读取'}
          </button>
        ) : null}
      </div>

      {open ? (
        <div className="connections">
          <WorkspaceRuntime runtime={runtime} error={runtimeError} loading={runtimeLoading} inactive={workspace.status !== 'running' && workspace.status !== 'starting'} outdated={Boolean(workspace.template_outdated)} />
          <h4>{copy.workspaces.connectionsTitle}</h4>
          <p className="muted small">{copy.workspaces.connectionsDesc}</p>
          {busy && !connections ? <Skeleton lines={3} /> : null}
          {error ? <ErrorState error={error} compact onRetry={() => void loadConnections()} /> : null}
          {connections && connectionExpired ? (
            <Alert
              tone="warning"
              title="连接信息已过期"
              action={
                <button type="button" className="btn btn-small btn-secondary" onClick={() => void loadConnections()}>
                  重新读取
                </button>
              }
            >
              上次观测于 {formatDateTime(connections.observed_at)}。为避免使用失效入口，请刷新后重试。
            </Alert>
          ) : null}
          {connections && !connectionExpired ? (
            <ul className="connection-list">
              {connections.items.map((connection) => (
                <ConnectionRow key={connection.kind} connection={connection} policy={policy} />
              ))}
            </ul>
          ) : null}
          <p className="quota-footnote">{copy.workspaces.observedNote}</p>
        </div>
      ) : null}
    </article>
  )
}

function handoffHint(kind: Connection['kind']): string | null {
  if (kind === 'vscode_desktop') return '在 Coder 工作区页选择 VS Code Desktop，再按客户端提示完成登录和连接。'
  if (kind === 'ports') return '在 Coder 工作区页打开 Ports 预览，仅本人可访问。'
  return null
}

function ConnectionRow({ connection, policy }: { connection: Connection; policy: ReturnType<typeof resolveLinkPolicy> }) {
  const href = connection.href ? safeCoderHref(connection.href, policy) : null
  const unsafe = Boolean(connection.href) && !href
  const description = connectionDescZh(connection.kind)
  const hint = connection.access_mode === 'coder_handoff' ? handoffHint(connection.kind) : null
  // 交接类已经有具体下一步时，不再重复通用原因。
  const reason = connection.access_mode === 'coder_handoff' && hint ? null : reasonZh(connection.reason_code)

  let action = null
  if (unsafe) {
    action = <span className="connection-note danger-text">{copy.workspaces.unsafe}</span>
  } else if (connection.status === 'ready' && connection.access_mode === 'instruction' && connection.command) {
    action = <CopyButton value={connection.command} label={copy.workspaces.copySsh} copiedLabel={copy.workspaces.sshCopied} />
  } else if (connection.status === 'ready' && connection.access_mode === 'direct' && href) {
    action = (
      <a className="btn btn-small btn-primary" href={href} target="_blank" rel="noopener noreferrer">
        {copy.workspaces.open}
      </a>
    )
  } else if (connection.status === 'handoff' && connection.access_mode === 'coder_handoff' && href) {
    action = (
      <a className="btn btn-small btn-secondary" href={href} target="_blank" rel="noopener noreferrer">
        {copy.workspaces.handoff}
      </a>
    )
  } else {
    action = (
      <button type="button" className="btn btn-small btn-ghost" disabled>
        {connectionStatusZh(connection.status)}
      </button>
    )
  }

  return (
    <li className="connection-row">
      <div className="connection-main">
        <div className="connection-title">
          <strong>{connectionKindZh(connection.kind)}</strong>
          <Pill tone={unsafe ? 'danger' : connectionTone(connection.status)}>
            {unsafe ? copy.workspaces.unavailable : connectionStatusZh(connection.status)}
          </Pill>
          <span className="muted small">{accessModeZh(connection.access_mode)}</span>
        </div>
        <p className="muted small">{description}</p>
        {reason ? <p className="connection-note">{reason}</p> : null}
        {hint ? <p className="connection-note muted small">{hint}</p> : null}
      </div>
      <div className="connection-action">{action}</div>
    </li>
  )
}
