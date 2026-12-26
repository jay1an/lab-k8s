import { Link } from 'react-router-dom'
import { ArrowUpRight, Boxes, ChevronLeft, Database, FileDown, FolderCode, FolderOpen, FolderSync, HardDrive, RefreshCw } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { hasProjectViews } from '../lib/storageAccess'
import { useStorageAccess } from '../portal/StorageAccess'
import { HomeCard } from '../components/HomeCard'
import { BackupSection } from '../components/BackupSection'
import { CopyButton } from '../components/CopyButton'
import { PageHeader } from '../components/ui'
import { cloudDriveConfig, cloudFilesUrl, personalFolderUrl } from '../lib/cloudDrive'
import { refreshPortalData } from '../lib/refresh'
import { formatBytes } from '../lib/format'
import { PersonalDiskUsage } from '../components/PersonalDiskUsage'
import type { Home } from '../api/types'
import './overview.css'
import './storage.css'

function Path({ value }: { value: string }) {
  return <div className="disk-path"><code>{value}</code><CopyButton value={value} label="复制路径" /></div>
}

function Space({ home, username }: { home: Home; username: string }) {
  const capacity = home.quota.hard_limit_bytes
  const { access } = useStorageAccess()
  const cloud = cloudDriveConfig()
  const projects = personalFolderUrl(cloud, 'projects')
  const results = personalFolderUrl(cloud, 'results')
  return <section className="desk-panel disk-main">
    <header><h2><HardDrive />工作区个人盘</h2><strong>{formatBytes(capacity)}</strong></header>
    <Path value={'/home/' + username} />
    <PersonalDiskUsage disk={home.disk_usage} />
    <p>你的工作区共用这块盘。停止或删除工作区后，文件仍会保留。</p>
    {hasProjectViews(access) && projects && results && <div className="disk-folders">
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
  </section>
}

function Locations() {
  const cloud = cloudDriveConfig()
  const { access, error, retry } = useStorageAccess()
  const libraries = [
    { key:'datasets', Icon: Database, label:'公共数据集', url:cloud.datasetsUrl },
    { key:'models', Icon: Boxes, label:'公共模型', url:cloud.modelsUrl },
  ] as const
  const hasLibraries = cloud.libraryEnabled || access?.datasets || access?.models
  return <div className="desk-col">
    {Boolean(error) && <section className="desk-panel">暂时无法读取挂载路径。<button className="btn btn-small btn-ghost" onClick={retry}>重试</button></section>}
    {(cloud.enabled || Boolean(access?.exchange_bytes)) && <section className="desk-panel disk-links">
      <header><h2>个人文件</h2></header>
      {access?.exchange_bytes ? <div className="disk-dir">
        <h3><FolderSync />我的实验文件</h3>
        <p>{formatBytes(access.exchange_bytes)} · {access.cloud_exchange===false ? '工作区可用，网盘待连接' : '在工作区和网盘间传文件'}</p>
        <Path value="/exchange" />
        {cloud.enabled && access.cloud_exchange!==false && <a href={cloudFilesUrl(cloud, true)} target="_blank" rel="noopener noreferrer">打开我的实验文件<ArrowUpRight /></a>}
      </div> : null}
      {cloud.enabled && <div className="disk-dir">
        <h3><FolderOpen />Nextcloud 网盘</h3>
        <p>Documents 是你的个人目录，保存在 NAS 上。</p>
        <a href={cloudFilesUrl(cloud)} target="_blank" rel="noopener noreferrer">打开我的文件<ArrowUpRight /></a>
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
  const ready = me.home.status === 'READY' && me.home.quota.configured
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
