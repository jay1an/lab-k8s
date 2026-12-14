import { Link, useNavigate } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { QuotaGrid } from '../components/QuotaGrid'
import { HomeCard, PoolCard } from '../components/HomeCard'
import { GrantTable } from '../components/tables'
import { CopyButton } from '../components/CopyButton'
import { Alert, PageHeader, Pill, Section } from '../components/ui'
import { tierLabel } from '../lib/format'
import { copy } from '../i18n/zh'
import type { Pool } from '../api/types'
import { useAsync } from '../hooks/useAsync'
import { r15Client } from '../api/r15-adapter'
import { cpuCreationBlocker, poolAccess } from '../lib/pool_access'
import { cloudDriveConfig } from '../lib/cloudDrive'

export function OverviewPage() {
  const { me, reload, api } = usePortal()
  useVisibleMeRefresh()
  const navigate = useNavigate()
  const gpuTypes = useAsync(() => r15Client(api).listGPUTypes(), [api])
  if (!me) return null

  const { subject, usage, home, pools, grants } = me
  const visibleGrants = grants.filter((grant) => grant.state === 'ACTIVE' || grant.state === 'SCHEDULED').slice(0, 3)
  const suspended = subject.status === 'suspended'

  const requestForPool = (pool: Pool) => navigate(`/requests/new?pool=${encodeURIComponent(pool.id)}`)

  return (
    <>
      <PageHeader
        title={copy.overview.title}
        description={copy.overview.subtitle}
        actions={
          <>
            <button type="button" className="btn btn-ghost" onClick={reload}>
              {copy.common.refresh}
            </button>
            <Link className="btn btn-primary" to="/requests/new">
              {copy.common.requestResources}
            </Link>
          </>
        }
      />

      {suspended ? (
        <Alert tone="danger" title={copy.overview.suspendedTitle}>
          {copy.overview.suspendedBody}
        </Alert>
      ) : null}

      {cloudDriveConfig().enabled ? (
        <Section title="实验室网盘" description="个人文件与公共资料使用同一实验室账号；不提供第二套密码，也不替换工作区个人盘。">
          <div className="pool-grid">
            <article className="pool-card">
              <h3>实验室网盘</h3>
              <p className="muted small">打开 Nextcloud 查看个人文件；无需再次登录。公共资料上传、毕业论文提交入口待后端开放后显示，本页不承诺尚未上线的功能。</p>
              <a className="btn btn-primary" href={cloudDriveConfig().url} target="_blank" rel="noopener noreferrer">打开实验室网盘</a>
            </article>
            <article className="pool-card">
              <h3>与工作区个人盘的区别</h3>
              <p className="muted small">工作区个人盘是 <code>/home/&lt;用户名&gt;</code>，用于工作区内的代码和数据，停止或重启工作区后保留；它不等同于实验室网盘的私人文件空间。</p>
              <p className="muted small">工作区里的 <code>/datasets</code> 和 <code>/models</code> 是只读公共资源，不是个人上传目录。</p>
            </article>
          </div>
        </Section>
      ) : null}

      <section className="identity-strip">
        <div className="identity-main">
          <span className="avatar avatar-large" aria-hidden="true">
            {(subject.display_name ?? subject.username).slice(0, 1).toUpperCase()}
          </span>
          <div>
            <h2 className="identity-name">{subject.display_name ?? subject.username}</h2>
            <p className="muted">@{subject.username}</p>
          </div>
        </div>
        <div className="identity-badges">
          <Pill tone="info">{tierLabel(subject.tier)}</Pill>
          {subject.is_admin ? <Pill tone="warning">平台管理员</Pill> : null}
          <Pill tone={suspended ? 'danger' : 'success'}>{suspended ? '已停用' : '正常'}</Pill>
        </div>
      </section>

      <details className="identity-details">
        <summary>{copy.overview.accountDetails}</summary>
        <div className="identity-details-body">
          <span className="muted small">{copy.overview.stableId}</span>
          <code className="mono identity-uuid">{subject.coder_user_id}</code>
          <CopyButton value={subject.coder_user_id} />
        </div>
      </details>

      {subject.tier === 'advanced' && !subject.is_admin ? (
        <Alert tone="info" title={copy.overview.allPoolTitle}>
          {copy.overview.allPoolBody}
        </Alert>
      ) : null}

      <HomeCard home={home} limitBytes={usage.limits.home_bytes} isAdmin={subject.is_admin} />

      <Section
        title={copy.overview.quotaTitle}
        description={copy.overview.quotaDesc}
        actions={
          <Link className="btn btn-small btn-ghost" to="/requests">
            {copy.overview.viewRequests}
          </Link>
        }
      >
        <QuotaGrid view={usage} />
      </Section>

      <Section title={copy.overview.poolsTitle} description={copy.overview.poolsDesc}>
        <div className="pool-grid">
          {pools.map((pool) => (
            <PoolCard key={pool.id} pool={pool} tier={subject.tier} onRequest={requestForPool} cpuCreateHref={pool.id === 'cpu' ? '/templates' : undefined} cpuBlocker={pool.id === 'cpu' ? cpuCreationBlocker(me, pool) : null} authorized={poolAccess(me, pool.id).allowed} gpuCreateHref={`/workspaces/new?pool=${encodeURIComponent(pool.id)}`} tierAvailability={pool.id === 'gpu-standard' ? gpuTypes.data?.tiers?.standard : pool.id === 'gpu-premium' ? gpuTypes.data?.tiers?.premium : undefined} />
          ))}
        </div>
      </Section>

      <Section
        title={copy.overview.grantsTitle}
        description={copy.overview.grantsDesc}
        actions={
          <Link className="btn btn-small btn-ghost" to="/grants">
            {copy.overview.allGrants}
          </Link>
        }
      >
        <GrantTable items={visibleGrants} empty={copy.overview.grantsEmpty} emptyHint={copy.overview.grantsEmptyHint} />
        <p className="quota-footnote">{copy.overview.grantNote}</p>
      </Section>

      <Section title={copy.overview.nextTitle} description={copy.overview.nextDesc}>
        <div className="next-steps">
          <div>
            <h3>{copy.overview.nextHeading}</h3>
            <p className="muted">{copy.overview.nextBody}</p>
            <p className="muted small">
              <Link className="link" to="/resources">
                {copy.nav.resources}
              </Link>
              {' · '}
              <Link className="link" to="/workspaces">
                {copy.nav.workspaces}
              </Link>
            </p>
          </div>
          <div className="next-actions">
            <a className="btn btn-primary" href="/workspaces">
              {copy.overview.openWorkspaces}
            </a>
            <a className="btn btn-secondary" href="/templates">
              {copy.overview.browseTemplates}
            </a>
          </div>
        </div>
      </Section>
    </>
  )
}
