import { useState } from 'react'
import type { Connection, WorkspaceConnections, WorkspaceSummary } from '../api/resources-types'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import type { Tone } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { formatDateTime } from '../lib/format'
import { safeCoderHref } from '../lib/safeLink'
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
      return 'info'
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

export function WorkspacesPage() {
  const { api } = usePortal()
  const list = useAsync(() => api.listMyWorkspaces({ limit: 20 }), [api])

  return (
    <>
      <PageHeader
        title={copy.workspaces.title}
        description={copy.workspaces.subtitle}
        actions={
          <button type="button" className="btn btn-ghost" onClick={list.reload} disabled={list.loading}>
            {list.loading ? copy.common.loading : copy.workspaces.refresh}
          </button>
        }
      />

      <Alert tone="info" title="连接由 Coder 提供">
        本页只显示本人工作区与官方连接入口，不会在本页建立终端、SSH 或 IDE 会话。{copy.workspaces.statusNote}
        {copy.workspaces.coderLanguage}
      </Alert>

      <Section title={copy.workspaces.listTitle} description={copy.workspaces.listDesc}>
        {list.loading ? <Skeleton lines={4} /> : null}
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
        {list.data && list.data.items.length === 0 ? (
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
        {list.data && list.data.items.length > 0 ? (
          <div className="workspace-list">
            {list.data.items.map((workspace) => (
              <WorkspaceCard key={workspace.id} workspace={workspace} api={api} />
            ))}
          </div>
        ) : null}
      </Section>
    </>
  )
}

function WorkspaceCard({
  workspace,
  api,
}: {
  workspace: WorkspaceSummary
  api: ReturnType<typeof usePortal>['api']
}) {
  const [open, setOpen] = useState(false)
  const [state, setState] = useState<{ loading: boolean; data: WorkspaceConnections | null; error: unknown }>({
    loading: false,
    data: null,
    error: null,
  })

  const toggle = async () => {
    const next = !open
    setOpen(next)
    if (!next || state.data || state.loading) return
    setState({ loading: true, data: null, error: null })
    try {
      const data = await api.getWorkspaceConnections(workspace.id)
      setState({ loading: false, data, error: null })
    } catch (error) {
      setState({ loading: false, data: null, error })
    }
  }

  const coderHref = safeCoderHref(workspace.coder_url, workspace.coder_url)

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
        </div>
      </header>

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
      </div>

      {open ? (
        <div className="connections">
          <h4>{copy.workspaces.connectionsTitle}</h4>
          <p className="muted small">{copy.workspaces.connectionsDesc}</p>
          {state.loading ? <Skeleton lines={3} /> : null}
          {state.error ? <ErrorState error={state.error} compact onRetry={toggle} /> : null}
          {state.data ? (
            <ul className="connection-list">
              {state.data.items.map((connection) => (
                <ConnectionRow key={connection.kind} connection={connection} coderUrl={state.data!.coder_url} />
              ))}
            </ul>
          ) : null}
          <p className="quota-footnote">{copy.workspaces.observedNote}</p>
        </div>
      ) : null}
    </article>
  )
}

function ConnectionRow({ connection, coderUrl }: { connection: Connection; coderUrl: string }) {
  const href = connection.href ? safeCoderHref(connection.href, coderUrl) : null
  const unsafe = Boolean(connection.href) && !href
  const reason = reasonZh(connection.reason_code)
  const description = connectionDescZh(connection.kind)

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
        {connection.access_mode === 'coder_handoff' && !unsafe ? (
          <p className="connection-note muted small">{copy.workspaces.handoffNote}</p>
        ) : null}
      </div>
      <div className="connection-action">{action}</div>
    </li>
  )
}
