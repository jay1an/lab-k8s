import { Link } from 'react-router-dom'
import { ArrowRight, ChevronRight, CodeXml, Gpu, NotebookPen, Plus, RefreshCw, Terminal } from 'lucide-react'
import { EnvironmentRequest } from '../components/EnvironmentRequest'
import { useAsync } from '../hooks/useAsync'
import { r15Client } from '../api/r15-adapter'
import { ApiError } from '../api/client'
import type { Environment, EnvironmentVersion, WorkspaceImage } from '../api/environments'
import { Alert, EmptyState, ErrorState, PageHeader, Skeleton } from '../components/ui'
import { copy } from '../i18n/zh'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { refreshPortalData } from '../lib/refresh'
import { dedupeWorkspaceImages, environmentLaunch } from '../lib/workspace_catalog'
import { PersonalImagesSection } from '../components/PersonalImagesSection'
import './overview.css'
import './environments.css'
import './application.css'

export function currentBuild(version: EnvironmentVersion, image: WorkspaceImage) {
  return version.status === 'published' && image.kind !== 'personal' &&
    version.coder_template_version_id === image.template_version_id &&
    version.creation_options?.some(option => option.pool === image.pool &&
      option.coder_environment_value === image.environment && option.template_slug === image.template_slug)
}

export function tools(version?: EnvironmentVersion) {
  if (!version) return ''
  return [
    version.python_version && 'Python ' + version.python_version,
    version.pytorch_version && 'PyTorch ' + version.pytorch_version,
    version.cuda_version && 'CUDA ' + version.cuda_version,
    version.ide_version && 'IDE ' + version.ide_version,
  ].filter(Boolean).join(' · ')
}

export function useOfficialImages() {
  const { api, me } = usePortal()
  const owner=me?.subject.coder_user_id
  return useAsync(async () => {
    const result = await r15Client(api).listWorkspaceImages()
    if (!result) return null
    return dedupeWorkspaceImages(result.items).filter(image => image.kind !== 'personal')
  }, [api, owner], owner)
}

function EnvironmentRow({ image, records }: { image: WorkspaceImage; records: Environment[] }) {
  const record = records.find(item => item.versions.some(v => currentBuild(v, image)))
  const current = record?.versions.find(v => currentBuild(v, image))
  const gpu = image.pool !== 'cpu'
  const Icon = gpu ? Gpu : image.jupyter ? NotebookPen : image.label.includes('VS Code') ? CodeXml : Terminal
  const name = record?.name || image.label
  return <article className="env-row">
    <div className="desk-glyph"><Icon /></div>
    <div className="env-stack">
      <h3>{name}</h3>
      <p>{[tools(current), gpu && image.jupyter && 'JupyterLab',
        !gpu && (image.jupyter ? '交互式笔记本' : '终端开发'),
        gpu && image.max_gpu_cards > 0 && '最多 ' + image.max_gpu_cards + ' 张卡'].filter(Boolean).join(' · ')}</p>
    </div>
    <div className="env-actions">
      {record && <Link className="btn btn-ghost btn-small" aria-label={name + ' 版本记录'}
        to={'/environments/' + encodeURIComponent(record.environment_id)}>版本记录</Link>}
      <Link className="btn btn-secondary" aria-label={'使用 ' + name + ' 创建工作区'} to={environmentLaunch(image)}>创建工作区<ArrowRight /></Link>
    </div>
  </article>
}

export function EnvironmentsPage() {
  const { api, env, me } = usePortal()
  const training = useTrainingAccess()
  const catalog = useOfficialImages()
  const records = useAsync(() => env.mode === 'fixture'
    ? Promise.resolve({ items: [] as Environment[] }) : r15Client(api).listEnvironments(), [api, env.mode])
  const owner = me?.subject.coder_user_id
  const requests = useAsync(async () => {
    if (env.mode === 'fixture' || !api.listMyImageRequests) return []
    const page = await api.listMyImageRequests()
    return page.items.filter(row => !row.requester_id || row.requester_id === owner)
  }, [api, env.mode, owner], owner)
  const unsupported = catalog.error instanceof ApiError && [404,501].includes(catalog.error.status)
  const legacy = unsupported || (!catalog.error && !catalog.loading && catalog.data == null)
  const items = catalog.error ? [] : catalog.data ?? []
  return <div className="desk environments">
    <PageHeader title={copy.environments.title} actions={<>
      <button className="btn btn-ghost icon-button" type="button" title="刷新" aria-label="刷新" onClick={refreshPortalData}><RefreshCw /></button>
      <Link className="btn btn-primary" to="/environments/request"><Plus />{copy.environments.requestNew}</Link>
    </>} />
    <div className="desk-col">
      <section className="desk-panel env-panel">
        <header><h2>基础环境</h2>{training.enabled && <Link to="/training/new">新建 GPU 任务<ChevronRight /></Link>}</header>
        {catalog.loading && !catalog.data && <Skeleton lines={3} />}
        {catalog.error && !unsupported ? <ErrorState error={catalog.error} onRetry={catalog.reload} /> : null}
        {legacy && <Alert tone="info" title={copy.environments.pendingTitle} />}
        {items.map(image => <EnvironmentRow key={image.template_slug + '/' + image.environment}
          image={image} records={records.error ? [] : records.data?.items ?? []} />)}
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
