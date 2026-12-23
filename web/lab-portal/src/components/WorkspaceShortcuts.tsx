import { AppWindow, BookOpen, SquareTerminal } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { WorkspaceSummary } from '../api/resources-types'
import { useWorkspaceConnections } from '../hooks/useWorkspaceConnections'
import { copy } from '../i18n/zh'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import { safeCoderHref } from '../lib/safeLink'
import { usePortal } from '../portal/PortalProvider'
import { CopyButton } from './CopyButton'

const apps = [
  ['terminal', SquareTerminal, '网页终端'],
  ['jupyterlab', BookOpen, 'JupyterLab'],
  ['vscode_web', AppWindow, 'VS Code'],
] as const

export function WorkspaceShortcuts({ row, to }: { row: WorkspaceSummary; to: string }) {
  const { env } = usePortal()
  const { current, loading, error, reload } = useWorkspaceConnections(row)
  const policy = resolveLinkPolicy(env?.mode)
  const shortcuts = apps.flatMap(([kind, Icon, name]) => {
    const app = current?.items.find(i => i.kind === kind && i.status === 'ready' && i.access_mode === 'direct')
    const href = app?.href && safeCoderHref(app.href, policy)
    return href ? [<a key={kind} className="btn btn-small btn-secondary" href={href} target="_blank" rel="noopener noreferrer">
      <Icon aria-hidden="true" />{name}
    </a>] : []
  })
  const ssh = current?.items.find(i => i.kind === 'ssh' && i.status === 'ready' && i.access_mode === 'instruction' &&
    (!i.href || safeCoderHref(i.href, policy)))?.command
  return <div className="desk-launch" role="group" aria-label={row.name + ' 的连接方式'}>
    {loading ? <span className="muted small" role="status">正在获取连接…</span> :
      error ? <button className="btn btn-small btn-secondary" onClick={reload}>重新获取连接</button> :
        <>
          {shortcuts.length ? shortcuts : <Link className="btn btn-small btn-secondary" to={to}>查看连接方式</Link>}
          {ssh && <CopyButton label={copy.workspaces.copySsh} value={ssh} copiedLabel={copy.workspaces.sshCopied} />}
        </>}
  </div>
}
