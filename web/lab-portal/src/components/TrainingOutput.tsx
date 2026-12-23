import { useEffect } from 'react'
import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { trainingID } from '../api/training'
import type { WorkspaceSummary } from '../api/resources-types'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { useWorkspaceConnections } from '../hooks/useWorkspaceConnections'
import { resolveLinkPolicy, type LinkPolicy } from '../lib/linkPolicy'
import { safeCoderHref } from '../lib/safeLink'
import { CopyButton } from './CopyButton'

// Append only the job directory under the verified application root. Do not
// reuse user-supplied filenames, commands, redirect targets or domain labels.
export function outputHref(href: string | null | undefined, policy: LinkPolicy | null, id: string) {
  const safe = safeCoderHref(href, policy)
  if (!safe || !policy || !trainingID.test(id)) return null
  const url = new URL(safe)
  if (url.search || url.hash) return null
  if (url.origin === new URL(policy.accessUrl).origin) {
    if (!/^\/@[\w.-]+\/[\w.-]+\/apps\/jupyterlab\/$/.test(url.pathname)) return null
  } else if (!url.hostname.startsWith('jupyterlab--') || url.pathname !== '/') return null
  return new URL('lab/tree/LabRuns/' + id + '/project', url).href
}

function OpenWorkspace() {
  return <Link className="btn btn-secondary" to="/workspaces">我的工作区</Link>
}

function Notebook({ rows, id }: { rows: WorkspaceSummary[]; id: string }) {
  const { env } = usePortal()
  const { current } = useWorkspaceConnections(rows[0])
  const app = current?.items.find(item =>
    item.kind === 'jupyterlab' && item.status === 'ready' && item.access_mode === 'direct')
  const href = outputHref(app?.href, resolveLinkPolicy(env?.mode), id)
  if (href) return <a href={href} title={rows[0].name} target="_blank" rel="noopener noreferrer"
    className="btn btn-secondary">在 JupyterLab 打开<ArrowUpRight aria-hidden="true" /></a>
  // A VS Code-only workspace may precede a Jupyter-capable workspace.
  if (current && rows.length > 1) return <Notebook key={rows[1].id} rows={rows.slice(1)} id={id} />
  return <OpenWorkspace />
}

export function TrainingOutput({ id }: { id: string }) {
  const { api, me } = usePortal()
  const owner = me?.subject.status === 'active' ? me.subject.coder_user_id : ''
  const query = useAsync(async () => {
    if (!owner || !api.listMyWorkspaces) return null
    const { items } = await api.listMyWorkspaces({ limit: 20 })
    const rows: WorkspaceSummary[] = items.filter(row =>
      row.owner_id === owner && row.status === 'running' && row.agent_status === 'connected')
    rows.sort((a, b) => (a.base_gpu_cards ?? 0) - (b.base_gpu_cards ?? 0))
    return { owner, rows: rows.slice(0, 3) }
  }, [api, owner], owner)
  useEffect(() => {
    function resume() {
      if (document.visibilityState === 'visible') query.reload()
    }
    document.addEventListener('visibilitychange', resume)
    return () => document.removeEventListener('visibilitychange', resume)
  }, [query.reload])

  const rows = owner && query.data?.owner === owner && !query.error ? query.data.rows : []
  const folder = '~/LabRuns/' + id + '/project'
  return <section className="task-sheet task-location">
    <div><h2>个人盘中的输出</h2><code>{folder}</code></div>
    <CopyButton value={folder} label="复制目录" />
    {rows.length ? <Notebook rows={rows} id={id} key={rows[0].id} /> : <OpenWorkspace />}
  </section>
}
