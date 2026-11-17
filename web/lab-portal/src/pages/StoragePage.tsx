import { Link } from 'react-router-dom'
import { usePortal } from '../portal/PortalProvider'
import { HomeCard } from '../components/HomeCard'
import { Alert, PageHeader, Section } from '../components/ui'
import { formatLimit } from '../lib/format'
import { scratchSupplyEnabled } from '../lib/capabilities'
import { copy } from '../i18n/zh'

export function StoragePage() {
  const { me } = usePortal()
  if (!me) return null
  const scratchLimit = me.usage.limits.scratch_bytes
  const scratchEnabled = scratchSupplyEnabled && typeof scratchLimit === 'number' && scratchLimit > 0

  return (
    <>
      <PageHeader
        title={copy.storage.title}
        description={copy.storage.subtitle}
        actions={
          <Link className="btn btn-ghost" to="/">
            {copy.common.backToOverview}
          </Link>
        }
      />

      <HomeCard home={me.home} limitBytes={me.usage.limits.home_bytes} isAdmin={me.subject.is_admin} />

      <Section title={copy.storage.scratchTitle} description={copy.storage.scratchDesc}>
        {scratchEnabled ? (
          <Alert tone="info" title={copy.storage.scratchEnabled(formatLimit(scratchLimit))}>
            {copy.storage.scratchEnabledBody}
          </Alert>
        ) : (
          <Alert tone="warning" title={copy.storage.scratchDisabledTitle}>
            {copy.storage.scratchDisabledBody}
            {typeof scratchLimit === 'number' && scratchLimit > 0 ? (
              <> {copy.storage.scratchAllowance(formatLimit(scratchLimit))}</>
            ) : null}
          </Alert>
        )}
        <ul className="plain-list">
          <li>
            <strong>临时：</strong>
            {copy.storage.scratchTemporary}
          </li>
          <li>
            <strong>不备份：</strong>
            {copy.storage.scratchNotBackedUp}
          </li>
          <li>
            <strong>节点本地：</strong>
            {copy.storage.scratchNodeLocal}
          </li>
        </ul>
      </Section>

      <Section title={copy.storage.sharedTitle} description={copy.storage.sharedDesc}>
        <dl className="definitions">
          <div className="definition">
            <dt>{copy.storage.paths}</dt>
            <dd className="mono">/models · /datasets</dd>
          </div>
          <div className="definition">
            <dt>{copy.storage.access}</dt>
            <dd>{copy.storage.readOnly}</dd>
          </div>
          <div className="definition">
            <dt>{copy.storage.versioning}</dt>
            <dd>{copy.storage.versioningBody}</dd>
          </div>
        </dl>
        <p className="quota-footnote">{copy.storage.sharedNote}</p>
      </Section>

      <Section title={copy.storage.cacheTitle} description={copy.storage.cacheDesc}>
        <p className="muted">{copy.storage.cacheBody}</p>
      </Section>

      <Section title={copy.storage.survivesTitle}>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{copy.storage.colAction}</th>
                <th scope="col">{copy.storage.colHome}</th>
                <th scope="col">{copy.storage.colShared}</th>
                <th scope="col">{copy.storage.colScratch}</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>{copy.storage.stop}</td>
                <td>{copy.storage.kept}</td>
                <td>{copy.storage.unchanged}</td>
                <td>{copy.storage.reclaimed}</td>
              </tr>
              <tr>
                <td>{copy.storage.delete}</td>
                <td>{copy.storage.kept}</td>
                <td>{copy.storage.unchanged}</td>
                <td>{copy.storage.reclaimed}</td>
              </tr>
              <tr>
                <td>{copy.storage.otherNode}</td>
                <td>{copy.storage.sameHome}</td>
                <td>{copy.storage.sameVersion}</td>
                <td>{copy.storage.newEmpty}</td>
              </tr>
              <tr>
                <td>{copy.storage.accountRemoval}</td>
                <td>{copy.storage.separate}</td>
                <td>{copy.storage.unchanged}</td>
                <td>{copy.storage.reclaimed}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="quota-footnote">{copy.storage.survivesNote}</p>
      </Section>
    </>
  )
}
