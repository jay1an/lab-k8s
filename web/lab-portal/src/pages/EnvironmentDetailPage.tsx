import { Link, useParams } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { EmptyState, ErrorState, PageHeader, Pill, Skeleton } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import { copy } from '../i18n/zh'
import { formatDateTime } from '../lib/format'
import { EnvironmentInspector } from '../components/EnvironmentInspector'
import { componentSummary, componentsFor } from '../lib/environmentComponents'
import { currentBuild, tools, useOfficialImages } from '../hooks/useOfficialImages'
import { environmentLaunch } from '../lib/workspace_catalog'

const statuses = { draft:'草稿', testing:'测试中', published:'已发布', deprecated:'已停用', revoked:'已撤回' }

export function EnvironmentDetailPage() {
  const { environmentId } = useParams<{ environmentId: string }>()
  const { api } = usePortal()
  const catalog = useOfficialImages()
  const state = useAsync(async () => api.getEnvironment(environmentId ?? ''), [api, environmentId], environmentId)
  const versions = [...(state.data?.versions ?? [])].sort((a,b) =>
    (b.published_at ?? b.created_at ?? '').localeCompare(a.published_at ?? a.created_at ?? ''))
  return <div className="desk environments">
    <PageHeader title={state.data?.name ?? copy.environments.detailTitle}
      actions={<Link className="btn btn-ghost" to="/environments"><ArrowLeft />环境目录</Link>} />
    <section className="desk-panel env-panel">
      <header><h2>版本记录</h2>
        {versions.some(v=>v.status==='published') && state.data && !state.error &&
          <Link to={'/environments/request?environment=' + encodeURIComponent(state.data.environment_id)}>申请升级</Link>}
      </header>
      {state.loading && <Skeleton lines={3} />}
      {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
      {!state.loading && !state.error && !versions.length && <EmptyState title="暂无版本记录" />}
      {versions.map(version => {
        const usable = !catalog.error && catalog.data?.find(item => currentBuild(version, item))
        const details = usable && componentsFor(usable, version)
        const toolsText = details ? componentSummary(details) : tools(version)
        const agents = Object.entries(version.agent_versions ?? {}).map(([k,v]) => k + ' ' + v).join(' · ')
        return <article key={version.version_id} className="env-row">
          <div className="env-stack">
            <h3>{version.version_label}<Pill tone={usable ? 'success' : 'neutral'}>{usable ? '当前版本' : statuses[version.status] || '未知'}</Pill></h3>
            {version.published_at && <p>{formatDateTime(version.published_at)}</p>}
            {toolsText && <p>{toolsText}</p>}
            {agents && <p>{agents}</p>}
          </div>
          {usable && <EnvironmentInspector choices={[{ image: usable, version, name: state.data?.name || usable.label }]} />}
          {usable && <Link className="btn btn-secondary" to={environmentLaunch(usable)}>创建工作区</Link>}
        </article>
      })}
    </section>
  </div>
}
