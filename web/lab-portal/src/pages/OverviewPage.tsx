import { Link, useNavigate } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { QuotaGrid } from '../components/QuotaGrid'
import { HomeCard, PoolCard } from '../components/HomeCard'
import { GrantTable } from '../components/tables'
import { Alert, PageHeader, Section } from '../components/ui'
import { Pill } from '../components/ui'
import { tierLabel } from '../lib/format'
import type { Pool } from '../api/types'

export function OverviewPage() {
  const { me, reload } = usePortal()
  const navigate = useNavigate()
  if (!me) return null

  const { subject, usage, home, pools, grants } = me
  const visibleGrants = grants
    .filter((grant) => grant.state === 'ACTIVE' || grant.state === 'SCHEDULED')
    .slice(0, 3)
  const suspended = subject.status === 'suspended'

  const requestForPool = (pool: Pool) => navigate(`/requests/new?pool=${encodeURIComponent(pool.id)}`)

  return (
    <>
      <PageHeader
        title="Overview"
        description="Your Lab identity, entitlements and storage status. Quota is enforced by the Lab API and Kubernetes, not by this page."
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
          Your account is suspended. New workspace launches and requests are refused by the backend until an admin
          re-activates the account.
        </Alert>
      ) : null}

      <section className="identity-strip">
        <div className="identity-main">
          <span className="avatar avatar-large" aria-hidden="true">
            {(subject.display_name ?? subject.username).slice(0, 1).toUpperCase()}
          </span>
          <div>
            <h2 className="identity-name">{subject.display_name ?? subject.username}</h2>
            <p className="muted">
              @{subject.username} · account ID <span className="mono">{subject.coder_user_id}</span>
            </p>
          </div>
        </div>
        <div className="identity-badges">
          <Pill tone="info">{tierLabel(subject.tier)}</Pill>
          {subject.is_admin ? <Pill tone="warning">Platform Admin</Pill> : null}
          <Pill tone={suspended ? 'danger' : 'success'}>{suspended ? 'Suspended' : 'Active'}</Pill>
        </div>
      </section>

      {subject.tier === 'advanced' && !subject.is_admin ? (
        <Alert tone="info" title="All-Pool Member is a compute tier, not an admin role">
          You can request Standard and Premium pool resources directly within your quota. Approval, user management,
          audit and storage provisioning are restricted to Platform Admins.
        </Alert>
      ) : null}

      <HomeCard home={home} isAdmin={subject.is_admin} />

      <Section
        title="Quota"
        description="Limits, committed usage and reservations per resource. Empty usage stays “unavailable”, never 0."
        actions={
          <Link className="btn btn-small btn-ghost" to="/requests">
            View requests
          </Link>
        }
      >
        <QuotaGrid view={usage} />
      </Section>

      <Section
        title="Resource pools"
        description="Platform capability for each pool. Open means requests are accepted; it does not show physical free capacity."
      >
        <div className="pool-grid">
          {pools.map((pool) => (
            <PoolCard key={pool.id} pool={pool} tier={subject.tier} onRequest={requestForPool} />
          ))}
        </div>
      </Section>

      <Section
        title="Active grants"
        description="Temporary access granted by an admin. A grant is permission, not a reservation: admission still checks quota and free capacity."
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
          A grant only widens your entitlement for its window. It does not reserve a GPU, and it does not bypass the
          per-user quota or the live admission check.
        </p>
      </Section>

      <Section title="Next step" description="The portal prepares access; Coder runs the workspace.">
        <div className="next-steps">
          <div>
            <h3>Create or open a workspace in Coder</h3>
            <p className="muted">
              Terminal, SSH, VS Code, JupyterLab and port previews are provided by Coder. Launch stays blocked until
              Home is ready and your quota allows the requested specification.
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
