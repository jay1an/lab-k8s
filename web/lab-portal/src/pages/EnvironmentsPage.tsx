import { Link } from 'react-router-dom'
import { ArrowRight, ChevronRight, CodeXml, Gpu, NotebookPen, Plus, RefreshCw, Terminal } from 'lucide-react'
import { EnvironmentRequest } from '../components/EnvironmentRequest'
import { useAsync } from '../hooks/useAsync'
import { ApiError } from '../api/client'
import type { Environment, WorkspaceImage } from '../api/environments'
import { Alert, EmptyState, ErrorState, PageHeader, Skeleton } from '../components/ui'
import { copy } from '../i18n/zh'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { refreshPortalData } from '../lib/refresh'
import { environmentLaunch } from '../lib/workspace_catalog'
import { componentSummary, componentsFor } from '../lib/environmentComponents'
import { EnvironmentInspector } from '../components/EnvironmentInspector'
import { PersonalImagesSection } from '../components/PersonalImagesSection'
import { currentBuild, tools, useOfficialImages } from '../hooks/useOfficialImages'
import './overview.css'
import './environments.css'
import './application.css'

function describeImage(image: WorkspaceImage, records: Environment[]) {
  const record = records.find(item => item.versions.some(v => currentBuild(v, image)))
  const current = record?.versions.find(v => currentBuild(v, image))
  return { image, version: current, record, name: record?.name || image.label }
}

function EnvironmentRow({ entry }: {entry: ReturnType<typeof describeImage>}) {
  const { image, name, record, version } = entry
  const info = componentsFor(image, version)
  const gpu = image.pool !== 'cpu'
  const Icon = gpu ? Gpu : image.jupyter ? NotebookPen : image.label.includes('VS Code') ? CodeXml : Terminal
  const summary = info ? componentSummary(info) : tools(version) || (image.jupyter ? 'JupyterLab' : '终端开发')
  return <article className="env-row">
    <div className="desk-glyph"><Icon /></div>
    <div className="env-stack">
      <h3>{name}</h3>
      <p>{[summary,
        gpu && image.max_gpu_cards > 0 && '最多 ' + image.max_gpu_cards + ' 张卡'].filter(Boolean).join(' · ')}</p>
    </div>
    <div className="env-actions">
      <EnvironmentInspector choices={[entry]} />
      {record && <Link className="btn btn-ghost btn-small" aria-label={name + ' 版本记录'}
        to={'/environments/' + encodeURIComponent(record.environment_id)}>版本记录</Link>}
      <Link className="btn btn-secondary" aria-label={'使用 ' + name + ' 创建工作区'} to={environmentLaunch(image)}>创建工作区<ArrowRight /></Link>
    </div>
  </article>
}

export function EnvironmentsPage() {
  const { api, me } = usePortal()
  const training = useTrainingAccess()
  const catalog = useOfficialImages()
  const records = useAsync(async () => api.listEnvironments(), [api])
  const owner = me?.subject.coder_user_id
  const requests = useAsync(async () => {
    const page = await api.listMyImageRequests()
    return page.items.filter(row => !row.requester_id || row.requester_id === owner)
  }, [api, owner], owner)
  const unsupported = catalog.error instanceof ApiError && [404,501].includes(catalog.error.status)
  const legacy = unsupported || (!catalog.error && !catalog.loading && catalog.data == null)
  const items = catalog.error ? [] : catalog.data ?? []
  const entries = items.map(item => describeImage(item, records.error ? [] : records.data?.items ?? []))
  return <div className="desk environments">
    <PageHeader title={copy.environments.title} actions={<>
      <button className="btn btn-ghost icon-button" type="button" title="刷新" aria-label="刷新" onClick={refreshPortalData}><RefreshCw /></button>
      <Link className="btn btn-secondary" to="/environments/request"><Plus />{copy.environments.requestNew}</Link>
      <EnvironmentInspector key={owner} choices={entries} custom />
    </>} />
    <div className="desk-col">
      <section className="desk-panel env-panel">
        <header><h2>基础环境</h2>{training.enabled && <Link to="/training/new">新建 GPU 任务<ChevronRight /></Link>}</header>
        {catalog.loading && !catalog.data && <Skeleton lines={3} />}
        {catalog.error && !unsupported ? <ErrorState error={catalog.error} onRetry={catalog.reload} /> : null}
        {legacy && <Alert tone="info" title={copy.environments.pendingTitle} />}
        {entries.map(entry => <EnvironmentRow key={owner + '/' + entry.image.template_version_id + '/' +
          entry.image.environment} entry={entry} />)}
        {legacy && records.data?.items.map(record => <Link className="env-history-link" key={record.environment_id}
          to={'/environments/' + encodeURIComponent(record.environment_id)}>{record.name}<ChevronRight /></Link>)}
        {!catalog.loading && !catalog.error && catalog.data?.length === 0 && <EmptyState title="暂无可用的基础环境" />}
        {records.error ? <ErrorState compact error={records.error} onRetry={records.reload} /> : null}
      </section>
      <PersonalImagesSection />
      {requests.data?.length && !requests.error ? <section className="desk-panel env-requests">
        <header><h2>{copy.environments.myRequestsTitle}</h2>
          <Link to="/environments/request">查看全部<ChevronRight /></Link></header>
        {requests.data.slice(0,3).map(item => <EnvironmentRequest item={item} catalog={records.data?.items ?? []}
          key={item.request_id} />)}
      </section> : null}
    </div>
  </div>
}
