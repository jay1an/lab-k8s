import { ArrowUpRight, Boxes, Database, FolderOpen, FolderSync, HardDrive, RefreshCw } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useStorageAccess } from '../hooks/useStorageAccess'
import { HomeCard } from '../components/HomeCard'
import { BackupSection } from '../components/BackupSection'
import { CopyButton } from '../components/CopyButton'
import { PageHeader } from '../components/ui'
import { cloudDriveConfig, cloudFilesUrl } from '../lib/cloudDrive'
import { refreshPortalData } from '../lib/refresh'
import { formatBytes, formatDateTime } from '../lib/format'
import type { Home } from '../api/types'
import './overview.css'
import './storage.css'

function Path({ value }: { value: string }) {
  return <div className="disk-path"><code>{value}</code><CopyButton value={value} label="复制路径" /></div>
}

function Space({ home, username }: { home: Home; username: string }) {
  const disk = home.disk_usage
  const capacity = home.quota.hard_limit_bytes
  const used = disk?.status === 'fresh' ? disk.used_bytes : undefined
  const total = disk?.status === 'fresh' && disk.total_bytes ? disk.total_bytes : capacity
  const free = disk?.status === 'fresh' ? disk.available_bytes : undefined
  return <section className="desk-panel disk-main">
    <header><h2><HardDrive />工作区个人盘</h2><strong>{formatBytes(capacity)}</strong></header>
    <Path value={'/home/' + username} />
    <div className="disk-space">
      <span>已用 <b>{used == null ? '未知' : formatBytes(used)}</b></span>
      {free != null && <span>可用 <b>{formatBytes(free)}</b></span>}
      {disk?.observed_at && <span>{disk.status === 'fresh' ? '更新于' : '上次测量'} {formatDateTime(disk.observed_at)}</span>}
    </div>
    {total != null && total > 0 && used != null && <meter aria-label="个人盘使用量" value={Math.min(total, used)} max={total} high={total * .9} optimum={0} />}
    <p>你的工作区共用这块盘。停止或删除工作区后，文件仍会保留。</p>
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
        <p>{formatBytes(access.exchange_bytes)} · 在工作区和网盘间传文件</p>
        <Path value="/exchange" />
        {cloud.enabled && <a href={cloudFilesUrl(cloud, true)} target="_blank" rel="noopener noreferrer">打开我的实验文件<ArrowUpRight /></a>}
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
  useVisibleMeRefresh()
  if (!me) return null
  const ready = me.home.status === 'READY' && me.home.quota.configured
  return <div className="desk storage">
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
