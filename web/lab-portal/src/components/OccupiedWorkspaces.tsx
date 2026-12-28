import { Link } from 'react-router-dom'
import { useWorkspaceList } from '../hooks/useWorkspaceList'
import { formatResourceBytes } from '../lib/format'
import { resolveLinkPolicy } from '../lib/linkPolicy'
import { safeCoderHref } from '../lib/safeLink'
import { usePortal } from '../portal/PortalProvider'
import { WorkspaceAction } from './WorkspaceAction'

// Keep the draft or queued job open. Only suggest workspaces currently
// consuming the resource in question, never start or stop them on a timer.
export function OccupiedWorkspaces({ gpuOnly = false }: { gpuOnly?: boolean }) {
  const { env, releasing } = usePortal()
  const list = useWorkspaceList()
  const policy = resolveLinkPolicy(env?.mode)
  const active = list.items.flatMap(({ row, snapshot }) => {
    if (row.status !== 'running') return []
    const cards = (row.base_gpu_cards ?? 0) + (row.extra_gpu_cards ?? row.gpu_extra_cards ?? 0)
    if (gpuOnly && !cards) return []
    const summary = row.spec ? [row.spec.cpu_millicores / 1000 + ' 核', formatResourceBytes(row.spec.memory_bytes)] : []
    if (cards) summary.push('GPU × ' + cards)
    return [{ row, snapshot, summary }]
  })
  if (list.error || !active.length) return null
  return <section aria-label="占用额度的工作区" className="busy-workspaces">
    {active.slice(0, 3).map(({ row, snapshot, summary }) => (
      <article key={row.id}>
        <Link to={'/workspaces?selected=' + encodeURIComponent(row.id)} target="_blank" rel="noopener noreferrer">
          <strong>{row.name}</strong>
          <small>{['运行中', ...summary].join(' · ')}</small>
        </Link>
        {releasing?.includes(row.id) || list.waiting === row.id ? <small role="status">停止中…</small> :
          snapshot?.canChange && <WorkspaceAction explicitStop key={snapshot.build} row={snapshot} changed={list.changed}
            coderHref={safeCoderHref(row.coder_url, policy)} />}
      </article>
    ))}
  </section>
}
