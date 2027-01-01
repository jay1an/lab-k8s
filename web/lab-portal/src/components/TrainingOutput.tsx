import { isCpuTemplate } from '../lib/workspaceHardware'
import { useEffect, useState, type ReactNode } from 'react'
import { ArrowUpRight, FolderOpen, LoaderCircle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { hasTrainingOutput, isRunningJob, trainingID, type TrainingJob } from '../api/training'
import type { WorkspaceSummary } from '../api/resources-types'
import { usePortal } from '../portal/PortalProvider'
import { useCloudLinks } from '../portal/useCloudLinks'
import { useWorkspaceList } from '../hooks/useWorkspaceList'
import type { Move } from '../api/coderWorkspaces'
import { ResumeNotebook } from './ResumeNotebook'
import { useWorkspaceConnections } from '../hooks/useWorkspaceConnections'
import { resolveLinkPolicy, type LinkPolicy } from '../lib/linkPolicy'
import { safeCoderHref } from '../lib/safeLink'
import { formatDateTime } from '../lib/format'
import { CopyButton } from './CopyButton'

// Append only the job directory under the verified application root. Do not
// reuse user-supplied filenames, commands, redirect targets or domain labels.
export function outputHref(href: string | null | undefined, policy: LinkPolicy | null, id: string, organize = false) {
  const safe = safeCoderHref(href, policy)
  if (!safe || !policy || !trainingID.test(id)) return null
  const url = new URL(safe)
  if (url.search || url.hash) return null
  if (url.origin === new URL(policy.accessUrl).origin) {
    if (!/^\/@[\w.-]+\/[\w.-]+\/apps\/jupyterlab\/$/.test(url.pathname)) return null
  } else if (!url.hostname.startsWith('jupyterlab--') || url.pathname !== '/') return null
  return new URL('lab/tree/LabRuns/' + id + (organize ? '/' : '/project'), url).href
}

function OpenWorkspace() {
  return <Link className="btn btn-secondary" to="/workspaces">我的工作区</Link>
}

function Notebook({ rows, id, fallback, starting, organize }: {
  rows: WorkspaceSummary[]; id: string; fallback: ReactNode; starting?: boolean; organize: boolean
}) {
  const { env } = usePortal()
  const { current, loading } = useWorkspaceConnections(rows[0])
  const app = current?.items.find(item =>
    item.kind === 'jupyterlab' && item.status === 'ready' && item.access_mode === 'direct')
  const href = outputHref(app?.href, resolveLinkPolicy(env?.mode), id, organize)
  if (href) return <a href={href} title={rows[0].name} target="_blank" rel="noopener noreferrer"
    className="btn btn-secondary">{organize ? '打开本次任务目录' : '在 JupyterLab 打开'}<ArrowUpRight aria-hidden="true" /></a>
  // A VS Code-only workspace may precede a Jupyter-capable workspace.
  if (current && rows.length > 1) return <Notebook key={rows[1].id} rows={rows.slice(1)} id={id} fallback={fallback} organize={organize} />
  if (loading || current?.items.some(item => item.kind === 'jupyterlab' &&
    (item.status === 'starting' || item.reason_code === 'app_unhealthy'))) {
    return starting ? <Link className="btn btn-secondary" to={'/workspaces?selected=' + rows[0].id}>
      <LoaderCircle className="spinning" aria-hidden="true" />正在启动 JupyterLab
    </Link> : <OpenWorkspace />
  }
  if (!current && !starting) return <OpenWorkspace />
  return fallback
}

function Viewer({ id, finished, organize }: { id: string; finished: boolean; organize: boolean }) {
  const { me } = usePortal()
  const list = useWorkspaceList()
  const [choosing, setChoosing] = useState(false)
  const [move, setMove] = useState<Move>()
  useEffect(() => {
    if (!move) return
    const timeout = setTimeout(() => setMove(undefined), 120_000)
    return () => clearTimeout(timeout)
  }, [move])
  if (list.error || !me || me.subject.status !== 'active') return <OpenWorkspace />
  const items = list.items.filter(({ row }) => row.owner_id === me.subject.coder_user_id)
  const ready = items.filter(({ row }) => row.status === 'running' && row.agent_status === 'connected')
  const target = move && items.find(item => item.row.id === move.id)
  const connected = move && ready.find(item => item.snapshot?.build === move.build && item.row.id === move.id)
  const progress = move && <Link to={'/workspaces?selected=' + move.id} className="btn btn-secondary">
    {target?.row.status === 'failed' ? '查看启动详情' : connected ? '查看工作区' :
      <><LoaderCircle className="spinning" />正在启动 {move.name}</>}
  </Link>
  if (move && !connected) return progress
  const choices = finished && !move && me.home.status === 'READY' && me.pools.some(p => p.id === 'cpu' && p.open) &&
    !items.some(({ row }) => row.status === 'starting' || row.status === 'running' && row.agent_status === 'connecting')
    ? items.flatMap(({ snapshot: s }) => s && isCpuTemplate(s.slug) && s.canChange && s.status === 'stopped' &&
      !(s.personal && s.needsUpdate) ? [s] : []) : []
  const fallback = progress || (choices.length ?
    <button type="button" className="btn btn-secondary" onClick={() => setChoosing(true)}><FolderOpen />{organize ? '用 CPU 整理' : '用 CPU 查看'}</button> :
    <OpenWorkspace />)
  const rows = connected ? [connected] : ready.sort((a, b) =>
    (a.row.base_gpu_cards ?? 0) - (b.row.base_gpu_cards ?? 0)).slice(0, 3)
  return <>
    {rows.length ? <Notebook rows={rows.map(item => item.row)} id={id} key={rows[0].snapshot?.build ?? rows[0].row.id}
      starting={!!connected} fallback={fallback} organize={organize} /> : fallback}
    {choosing && <ResumeNotebook choices={choices} onClose={() => setChoosing(false)} onStarted={result => {
      setChoosing(false)
      setMove(result)
      list.changed(result.id)
    }} />}
  </>
}

function useOutputFolder(id: string) {
  return useCloudLinks().jobResults(id)
}

export function ResultShortcut({ job }: { job: TrainingJob }) {
  const url = useOutputFolder(job.id)
  if (!url || isRunningJob(job) || !hasTrainingOutput(job)) return null
  return <a className="btn btn-secondary btn-small task-result-link" href={url}
    target="_blank" rel="noopener noreferrer" aria-label={'在网盘查看结果 · ' + job.spec.script + ' · ' + formatDateTime(job.created_at)}>
    查看结果<ArrowUpRight aria-hidden="true" />
  </a>
}

export function TrainingOutput({ id, finished, distributed, initialOrganize = false }: {
  id: string; finished: boolean; distributed?: boolean; initialOrganize?: boolean
}) {
  const { me } = usePortal()
  const results = useOutputFolder(id)
  const [expanded, setExpanded] = useState(initialOrganize)
  const canManage = finished && trainingID.test(id) && me?.subject.status === 'active'
  const organize = canManage && expanded
  const folder = '~/LabRuns/' + id + (organize ? '/' : '/project')
  return <section id="files" className="task-sheet task-location">
    <div><h2>{organize ? '本次任务目录' : '个人盘中的输出'}</h2><code>{folder}</code></div>
    <CopyButton value={folder} label="复制目录" />
    <div className="task-open">
      {finished && results && <a className="btn btn-primary" href={results} target="_blank" rel="noopener noreferrer">
        在网盘查看结果<ArrowUpRight aria-hidden="true" />
      </a>}
      {canManage && <button type="button" className="btn btn-secondary" aria-expanded={organize}
        aria-controls="task-storage" onClick={() => setExpanded(value => !value)}>
        {organize ? '返回训练结果' : '整理文件'}
      </button>}
      <Viewer id={id} finished={finished} organize={organize} key={me?.subject.coder_user_id} />
    </div>
    {canManage && <div className="task-storage" id="task-storage" hidden={!organize}>
      <p>在工作区打开上面的目录，选中文件即可删除。网盘只提供查看和下载。</p>
      <div>
        <span>在工作区终端查看各项大小</span>
        <CopyButton label="复制查看命令" value={'test ! -L "$HOME/LabRuns" && du -hax --max-depth=1 -- "$HOME/LabRuns/' + id + '"'} />
      </div>
      <p><code>packages</code> 是这次安装的依赖，<code>console.log</code>{distributed && <> 和 <code>console-peer.log</code></>} 是运行日志。
        <code>project</code> 可能有唯一的模型和结果，请先下载需要保留的文件。</p>
    </div>}
  </section>
}
