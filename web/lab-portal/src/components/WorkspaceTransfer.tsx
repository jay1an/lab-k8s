import { ArrowUpRight, FolderOpen } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { WorkspaceSummary } from '../api/resources-types'
import { useWorkspaceConnections } from '../hooks/useWorkspaceConnections'
import { useWorkspaceList } from '../hooks/useWorkspaceList'
import { hasReadyHome } from '../lib/homeDisk'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import { cpuCreationBlocker } from '../lib/pool_access'
import { readyAppHref } from '../lib/safeLink'
import { usePortal } from '../portal/PortalProvider'
import './workspace-transfer.css'

function WorkspaceLink({ row }: { row?: WorkspaceSummary }) {
  if (!row) return <Link className="btn btn-small btn-secondary" to="/workspaces">我的工作区</Link>
  return <Link className="btn btn-small btn-secondary" to={'/workspaces?selected=' + encodeURIComponent(row.id)}>
    {row.status === 'stopped' ? '前往启动工作区' : '查看工作区连接'}
  </Link>
}

type WorkspaceEntry = ReturnType<typeof useWorkspaceList>['items'][number]

function editorLink(ready: WorkspaceEntry[]) {
  const { row, snapshot } = ready[0]
  return <Editor key={[row.owner_id, row.id, snapshot?.build].join('/')} ready={ready} />
}

function Editor({ ready }: { ready: WorkspaceEntry[] }) {
  const { row } = ready[0]
  const { env } = usePortal()
  const { current, loading } = useWorkspaceConnections(row)
  const policy = resolveLinkPolicy(env?.mode)
  const lab = readyAppHref(current, 'jupyterlab', policy)
  const href = lab || readyAppHref(current, 'vscode_web', policy)
  if (!href && !loading && current && ready.length > 1) return editorLink(ready.slice(1))
  if (!href) return loading
    ? <span className="muted small" role="status">正在获取连接…</span> : <WorkspaceLink row={row} />
  return <>
    <a className="btn btn-small btn-secondary" href={href} target="_blank" rel="noopener noreferrer"
      title={row.name}>打开 {lab ? 'JupyterLab' : 'VS Code'}<ArrowUpRight aria-hidden="true" /></a>
    <p>把文件拖入左侧{lab ? '文件栏' : '资源管理器'}的目标文件夹即可上传。右键文件，选择“下载”（Download）。</p>
  </>
}

// All workspaces owned by this student share a home. Use a running editor
// first. Opening this component never starts a workspace or allocates a GPU.
function TransferTarget() {
  const { me } = usePortal()
  const list = useWorkspaceList()
  if (!me || list.error) return <WorkspaceLink />
  const own = list.items.filter(({ row }) => row.owner_id === me.subject.coder_user_id)
  const ready = own.filter(({ row }) => row.status === 'running' && row.agent_status === 'connected')
  if (ready.length) return editorLink(ready.slice(0, 3))
  if (list.loading && !own.length) return <span className="muted small" role="status">正在读取工作区…</span>
  const create = !own.length && !list.loadMore && !cpuCreationBlocker(me, me.pools.find(pool => pool.id === 'cpu'))
  return <>
    {create ? <Link className="btn btn-small btn-secondary" to="/workspaces/new?pool=cpu">创建 CPU 工作区</Link>
      : <WorkspaceLink row={own.length === 1 ? own[0].row : undefined} />}
    <p>打开工作区的 JupyterLab 或 VS Code。把文件拖入左侧文件栏即可上传，右键文件可下载。</p>
  </>
}

export function WorkspaceTransfer() {
  const { me } = usePortal()
  if (me?.subject.status !== 'active' || !hasReadyHome(me.home)) return null
  return <section className="workspace-transfer" aria-label="工作区文件传输">
    <h3><FolderOpen aria-hidden="true" />上传和下载个人文件</h3>
    <TransferTarget key={me.subject.coder_user_id} />
  </section>
}
