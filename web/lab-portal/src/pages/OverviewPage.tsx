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
        <Section title="资料与网盘" description="我的文件、公共数据集、公共模型与论文归档使用同一实验室账号；不替换工作区个人盘。">
          <div className="pool-grid">
            <article className="pool-card">
              <h3>我的文件</h3>
              <p className="muted small">打开 Nextcloud 查看个人文件；使用同一实验室账号。</p>
              <a className="btn btn-primary" href={cloudDriveConfig().url} target="_blank" rel="noopener noreferrer">打开我的文件</a>
            </article>
            <article className="pool-card">
              <h3>公共数据集</h3>
              {cloudDriveConfig().libraryEnabled ? (
                <>
                  <p className="muted small">在公共数据集页面点“上传资料”。发布后在工作区 <code>/datasets</code> 只读使用；同名冲突保留原件。</p>
                  <a className="btn btn-primary" href={cloudDriveConfig().datasetsUrl} target="_blank" rel="noopener noreferrer">打开公共数据集</a>
                </>
              ) : (
                <>
                  <p className="muted small">目录内上传页尚未切换。有权限的同学可以在“我的文件”的 <code>datasets</code> 浏览；上传位置是 <code>Library Uploads/datasets</code>，回执在 <code>Library Uploads/results</code>。上传即公开共享，论文请勿放入。</p>
                  <a className="btn btn-primary" href={cloudDriveConfig().url} target="_blank" rel="noopener noreferrer">到我的文件浏览</a>
                </>
              )}
            </article>
            <article className="pool-card">
              <h3>公共模型</h3>
              {cloudDriveConfig().libraryEnabled ? (
                <>
                  <p className="muted small">在公共模型页面点“上传资料”。发布后在工作区 <code>/models</code> 只读使用；同名冲突保留原件。</p>
                  <a className="btn btn-primary" href={cloudDriveConfig().modelsUrl} target="_blank" rel="noopener noreferrer">打开公共模型</a>
                </>
              ) : (
                <>
                  <p className="muted small">目录内上传页尚未切换。有权限的同学可以在“我的文件”的 <code>models</code> 浏览；上传位置是 <code>Library Uploads/models</code>，回执在 <code>Library Uploads/results</code>。上传即公开共享，论文请勿放入。</p>
                  <a className="btn btn-primary" href={cloudDriveConfig().url} target="_blank" rel="noopener noreferrer">到我的文件浏览</a>
                </>
              )}
            </article>
            <article className="pool-card">
              <h3>论文归档</h3>
              {cloudDriveConfig().papersEnabled ? (
                <>
                  <p className="muted small">包括毕业论文和已发表的期刊、会议等小论文，可按篇提交；学生只看自己的论文，教师确认归档；论文不进入公共库。</p>
                  <a className="btn btn-primary" href={cloudDriveConfig().papersUrl} target="_blank" rel="noopener noreferrer">打开论文归档</a>
                </>
              ) : (
                <p className="muted small">论文归档尚未接入；当前不能通过门户提交或确认论文。论文不要放入公共数据集或公共模型{cloudDriveConfig().libraryEnabled ? "。" : "或 Library Uploads。"}</p>
              )}
            </article>
            <article className="pool-card">
              <h3>与工作区个人盘的区别</h3>
              <p className="muted small">工作区个人盘是 <code>/home/&lt;用户名&gt;</code>，用于工作区内的代码和数据，停止或重启工作区后保留；它不等同于网盘的“我的文件”。</p>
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
