import { hasReadyHome } from '../lib/homeDisk'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Boxes, ChevronLeft, Database, FileDown, FolderCode, FolderOpen, FolderSync, HardDrive, RefreshCw } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useStorageAccess } from '../portal/StorageAccess'
import { HomeCard } from '../components/HomeCard'
import { BackupSection } from '../components/BackupSection'
import { CopyButton } from '../components/CopyButton'
import { PageHeader } from '../components/ui'
import { useCloudLinks } from '../portal/useCloudLinks'
import { refreshPortalData } from '../lib/refresh'
import { formatBytes } from '../lib/format'
import { WorkspaceTransfer } from '../components/WorkspaceTransfer'
import { PersonalDiskUsage } from '../components/PersonalDiskUsage'
import type { Home } from '../api/types'
import './overview.css'
import './storage.css'

function Path({ value }: { value: string }) {
  return <div className="disk-path"><code>{value}</code><CopyButton value={value} label="复制路径" /></div>
}

function Space({ home, username }: { home: Home; username: string }) {
  const capacity = home.quota.hard_limit_bytes
  const training = useTrainingAccess()
  const { projects, results, exchange } = useCloudLinks()
  const { access, error } = useStorageAccess()
  return <section className="desk-panel disk-main">
    <header><h2><HardDrive />工作区个人盘</h2><strong>{formatBytes(capacity)}</strong></header>
    <Path value={'/home/' + username} />
    <PersonalDiskUsage quota={home.quota} disk={home.disk_usage} />
    <p>你的工作区共用这块盘。停止或删除工作区后，文件仍会保留。</p>
    {!projects && !exchange && Boolean(access || error) && <WorkspaceTransfer />}
    {projects && results && <div className="disk-folders">
      <a href={projects} target="_blank" rel="noopener noreferrer" aria-label="在网盘打开我的项目">
        <FolderCode aria-hidden="true" />
        <span>我的项目<small>上传和更新代码</small></span>
        <code>~/projects</code><ArrowUpRight aria-hidden="true" />
      </a>
      <a href={results} target="_blank" rel="noopener noreferrer" aria-label="在网盘打开训练结果">
        <FileDown aria-hidden="true" />
        <span>训练结果<small>按任务查看和下载</small></span>
        <code>~/LabRuns</code><ArrowUpRight aria-hidden="true" />
      </a>
    </div>}
    {training.enabled && <details className="disk-training">
      <summary>整理训练文件</summary>
      <p>在工作区终端查看每次任务占用的空间，再从已结束的任务打开对应目录。</p>
      <div className="form-actions">
        <CopyButton label="复制查看命令" value={'test ! -L "$HOME/LabRuns" && du -hx --max-depth=1 -- "$HOME/LabRuns" | sort -hr'} />
        <Link className="btn btn-small btn-secondary" to="/training">按任务整理</Link>
      </div>
    </details>}
  </section>
}

function Locations() {
  const cloud = useCloudLinks()
  const { access, error, retry } = useStorageAccess()
  const libraries = [
    { key:'datasets', Icon: Database, label:'公共数据集', url:cloud.datasets },
    { key:'models', Icon: Boxes, label:'公共模型', url:cloud.models },
  ] as const
  const hasLibraries = libraries.some(({ key, url }) => url || access?.[key])
  return <div className="desk-col">
    {Boolean(error) && <section className="desk-panel">暂时无法读取挂载路径。<button className="btn btn-small btn-ghost" onClick={retry}>重试</button></section>}
    {(cloud.enabled || Boolean(access?.exchange_bytes)) && <section className="desk-panel disk-links">
      <header><h2>个人文件</h2></header>
      {access?.exchange_bytes ? <div className="disk-dir">
        <h3><FolderSync />我的实验文件</h3>
        <p>{formatBytes(access.exchange_bytes)} · {cloud.exchange ? '在工作区和网盘间传文件' : '仅工作区可用'}</p>
        <PersonalDiskUsage label="实验盘" disk={access.exchange_usage} />
        <Path value="/exchange" />
        {cloud.exchange && <a href={cloud.exchange} target="_blank" rel="noopener noreferrer">打开我的实验文件<ArrowUpRight /></a>}
      </div> : null}
      {cloud.enabled && <div className="disk-dir">
        <h3><FolderOpen />Nextcloud 网盘</h3>
        <p>Documents 是你的个人目录，保存在 NAS 上。</p>
        <a href={cloud.files} target="_blank" rel="noopener noreferrer">打开我的文件<ArrowUpRight /></a>
      </div>}
    </section>}
    {hasLibraries && <section className="desk-panel disk-links">
      <header><h2>公共库</h2>{(access?.datasets || access?.models) && <small>工作区内只读</small>}</header>
      {libraries.map(({ key, label, Icon, url }) => (url || access?.[key]) && <div className="disk-dir" key={key}>
        <h3><Icon />{url ? <a href={url} target="_blank" rel="noopener noreferrer">{label}<ArrowUpRight /></a> : label}</h3>
        {access?.[key] && <Path value={'/' + key} />}
      </div>)}
    </section>}
  </div>
}

export function StoragePage() {
  const { me } = usePortal()
  const workspace = useWorkspaceReturn()
  useVisibleMeRefresh()
  if (!me) return null
  const ready = hasReadyHome(me.home)
  return <div className="desk storage">
    {workspace && <Link className="setup-back" {...workspace.link}><ChevronLeft />返回创建工作区</Link>}
    <PageHeader title="个人磁盘" actions={<button className="btn btn-ghost icon-button" title="刷新" aria-label="刷新" onClick={refreshPortalData}><RefreshCw /></button>} />
    <div className="desk-grid">
      <div className="desk-col">
        {ready ? <Space home={me.home} username={me.subject.username} /> :
          <>
            <HomeCard home={me.home} limitBytes={me.usage?.limits?.home_bytes ?? null} isAdmin={false} />
            <p className="muted small">个人盘就绪后，你的工作区共用这块盘。</p>
          </>}
        <BackupSection key={me.subject.coder_user_id} />
      </div>
      <Locations />
    </div>
  </div>
}
