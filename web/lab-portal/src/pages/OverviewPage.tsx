import { Link, useNavigate } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { QuotaGrid } from '../components/QuotaGrid'
import { HomeCard, PoolCard } from '../components/HomeCard'
import { GrantTable } from '../components/tables'
import { CopyButton } from '../components/CopyButton'
import { Alert, PageHeader, Pill, Section } from '../components/ui'
import { tierLabel } from '../lib/format'
import type { Pool } from '../api/types'

export function OverviewPage() {
  const { me, reload } = usePortal()
  const navigate = useNavigate()
  if (!me) return null

  const { subject, usage, home, pools, grants } = me
  const visibleGrants = grants.filter((grant) => grant.state === 'ACTIVE' || grant.state === 'SCHEDULED').slice(0, 3)
  const suspended = subject.status === 'suspended'

  const requestForPool = (pool: Pool) => navigate(`/requests/new?pool=${encodeURIComponent(pool.id)}`)

  return (
    <>
      <PageHeader
        title="Overview"
        description="Your access, quota and storage at a glance."
        actions={
          <>
            <button type="button" className="btn btn-ghost" onClick={reload}>
              Refresh
            </button>
            <Link className="btn btn-primary" to="/requests/new">
              Request resources
            </Link>
          </>
        }
      />

      {suspended ? (
        <Alert tone="danger" title="Account suspended">
          Your account is on hold. Workspaces cannot start and new requests are not accepted until an administrator
          re-activates it.
        </Alert>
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
          {subject.is_admin ? <Pill tone="warning">Platform Admin</Pill> : null}
          <Pill tone={suspended ? 'danger' : 'success'}>{suspended ? 'Suspended' : 'Active'}</Pill>
        </div>
      </section>

      <details className="identity-details">
        <summary>Account details</summary>
        <div className="identity-details-body">
          <span className="muted small">Stable account ID (used for storage and grants)</span>
          <code className="mono identity-uuid">{subject.coder_user_id}</code>
          <CopyButton value={subject.coder_user_id} />
        </div>
      </details>

      {subject.tier === 'advanced' && !subject.is_admin ? (
        <Alert tone="info" title="You have All-Pool access">
          Standard GPU requests are direct within your quota; Premium stays closed until the hardware is available.
          Platform-admin tools are a separate role and are not included with this tier.
        </Alert>
      ) : null}

      <HomeCard home={home} isAdmin={subject.is_admin} />

      <Section
        title="Quota"
        description="What you can use, what is running, and what is left."
        actions={
          <Link className="btn btn-small btn-ghost" to="/requests">
            View requests
          </Link>
        }
      >
        <QuotaGrid view={usage} />
      </Section>

      <Section title="Resource pools" description="What each pool offers right now.">
        <div className="pool-grid">
          {pools.map((pool) => (
            <PoolCard key={pool.id} pool={pool} tier={subject.tier} onRequest={requestForPool} />
          ))}
        </div>
      </Section>

      <Section
        title="Active grants"
        description="Time-limited access approved for you."
        actions={
          <Link className="btn btn-small btn-ghost" to="/grants">
            All grants
          </Link>
        }
      >
        <GrantTable
          items={visibleGrants}
          empty="No active or scheduled grants."
          emptyHint="Request a GPU pool when you need temporary access beyond your tier."
        />
        <p className="quota-footnote">
          A grant adds access for its time window. It does not reserve a GPU, and your quota still applies when a
          workspace starts.
        </p>
      </Section>

      <Section title="Next step" description="Workspaces run in Coder.">
        <div className="next-steps">
          <div>
            <h3>Create or open a workspace in Coder</h3>
            <p className="muted">
              Coder provides Terminal, SSH, VS Code, JupyterLab and port previews. A workspace can start once Home is
              ready and your quota allows its size.
            </p>
          </div>
          <div className="next-actions">
            <a className="btn btn-primary" href="/workspaces">
              Open Workspaces
            </a>
            <a className="btn btn-secondary" href="/templates">
              Browse templates
            </a>
          </div>
        </div>
      </Section>
    </>
  )
}
