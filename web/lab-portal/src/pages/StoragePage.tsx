import { Link } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { HomeCard } from '../components/HomeCard'
import { Alert, PageHeader, Section } from '../components/ui'
import { formatLimit } from '../lib/format'
import { scratchSupplyEnabled } from '../lib/capabilities'

export function StoragePage() {
  const { me } = usePortal()
  if (!me) return null
  const scratchLimit = me.usage.limits.scratch_bytes
  const scratchEnabled = scratchSupplyEnabled && typeof scratchLimit === 'number' && scratchLimit > 0

  return (
    <>
      <PageHeader
        title="Storage"
        description="Persistent Home, read-only shared data, rebuildable cache and temporary Scratch. Only Home holds your authoritative files."
        actions={
          <Link className="btn btn-ghost" to="/">
            Back to overview
          </Link>
        }
      />

      <HomeCard home={me.home} isAdmin={me.subject.is_admin} />

      <Section
        title="Scratch"
        description="Temporary disk for a single workspace, reclaimed when the workspace stops."
      >
        {scratchEnabled ? (
          <Alert tone="info" title={`Scratch allowance: ${formatLimit(scratchLimit)}`}>
            Scratch is ephemeral. Copy results you want to keep to your Persistent Home before stopping the workspace.
          </Alert>
        ) : (
          <Alert tone="warning" title="Scratch is not enabled in this pilot">
            No Scratch disk is attached to workspaces yet. This is a pilot limitation, not an empty quota.
            {typeof scratchLimit === 'number' && scratchLimit > 0 ? (
              <> The service currently records a {formatLimit(scratchLimit)} allowance, but it cannot be used until the
              Scratch supply is connected.</>
            ) : null}{' '}
            Use the system temporary directory for data you can lose, and save anything important to Home.
          </Alert>
        )}
        <ul className="plain-list">
          <li><strong>Temporary:</strong> data is reclaimed on Stop or Delete and can be lost on node failure.</li>
          <li><strong>Not backed up:</strong> do not keep the only copy of a result here.</li>
          <li><strong>Node-local:</strong> a workspace cannot see another workspace&apos;s Scratch.</li>
        </ul>
      </Section>

      <Section title="Shared models and datasets" description="Published by admins, read-only in every workspace.">
        <dl className="definitions">
          <div className="definition">
            <dt>In-workspace paths</dt>
            <dd className="mono">/models · /datasets</dd>
          </div>
          <div className="definition">
            <dt>Access</dt>
            <dd>Read-only everywhere. Changes are rejected.</dd>
          </div>
          <div className="definition">
            <dt>Versioning</dt>
            <dd>Admins publish fixed versions with integrity checks; visible content can be replaced only by a new published version.</dd>
          </div>
        </dl>
        <p className="quota-footnote">
          These shared volumes do not count against your personal Home quota. A rebuildable cache may keep a copy on a
          compute node, but it is never the only copy of published data.
        </p>
      </Section>

      <Section title="Cache" description="Rebuildable, node-local copies of published data.">
        <p className="muted">
          Cache content is rebuilt from the published source and can be evicted by an administrator. It is never a place
          for personal files or results. Cache hit rates are not shown here; a missing figure is not zero.
        </p>
      </Section>

      <Section title="What survives what">
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Action</th>
                <th scope="col">Persistent Home</th>
                <th scope="col">Shared models / datasets</th>
                <th scope="col">Scratch</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Stop workspace</td>
                <td>Kept</td>
                <td>Unchanged</td>
                <td>Reclaimed</td>
              </tr>
              <tr>
                <td>Delete workspace</td>
                <td>Kept</td>
                <td>Unchanged</td>
                <td>Reclaimed</td>
              </tr>
              <tr>
                <td>Start on another node</td>
                <td>Same Home volume</td>
                <td>Same published version</td>
                <td>New, empty</td>
              </tr>
              <tr>
                <td>Account removal</td>
                <td>Separate controlled process</td>
                <td>Unchanged</td>
                <td>Reclaimed</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="quota-footnote">
          Deleting a workspace removes compute resources only. Account and Home data removal is a separate, audited
          process — the portal does not expose it.
        </p>
      </Section>
    </>
  )
}
