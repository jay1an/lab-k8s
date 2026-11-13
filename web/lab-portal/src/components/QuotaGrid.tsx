import type { UsageView } from '../api/types'
import { formatBytes, formatCount, formatCountLimit, formatCpu, formatCpuLimit, NOT_CONFIGURED } from '../lib/format'
import { Alert, Unknown } from './ui'

interface QuotaRow {
  key: string
  label: string
  limit: number | null | undefined
  used: number | null | undefined
  reserved: number | null | undefined
  remaining: number | null | undefined
  unit: string
  format: (value: number | null | undefined) => string
  formatLimit: (value: number | null | undefined) => string
}

function rowsFor(view: UsageView): QuotaRow[] {
  const { limits, usage, reserved, effective } = view
  return [
    {
      key: 'cpu',
      label: 'CPU',
      limit: limits.cpu_millicores,
      used: usage.cpu_millicores,
      reserved: reserved.cpu_millicores,
      remaining: effective.cpu_millicores,
      unit: 'vCPU',
      format: formatCpu,
      formatLimit: formatCpuLimit,
    },
    {
      key: 'memory',
      label: 'Memory',
      limit: limits.memory_bytes,
      used: usage.memory_bytes,
      reserved: reserved.memory_bytes,
      remaining: effective.memory_bytes,
      unit: '',
      format: formatBytes,
      formatLimit: formatBytes,
    },
    {
      key: 'gpu-standard',
      label: 'Standard GPU',
      limit: limits.gpu_standard,
      used: usage.gpu_standard,
      reserved: reserved.gpu_standard,
      remaining: effective.gpu_standard,
      unit: 'GPUs',
      format: (value) => formatCount(value),
      formatLimit: formatCountLimit,
    },
    {
      key: 'gpu-premium',
      label: 'Premium GPU',
      limit: limits.gpu_premium,
      used: usage.gpu_premium,
      reserved: reserved.gpu_premium,
      remaining: effective.gpu_premium,
      unit: 'GPUs',
      format: (value) => formatCount(value),
      formatLimit: formatCountLimit,
    },
    {
      key: 'workspaces',
      label: 'Workspaces',
      limit: limits.max_workspaces,
      used: usage.workspaces,
      reserved: reserved.workspaces,
      remaining: effective.workspaces,
      unit: '',
      format: (value) => formatCount(value),
      formatLimit: formatCountLimit,
    },
    {
      key: 'scratch',
      label: 'Scratch',
      limit: limits.scratch_bytes,
      used: usage.scratch_bytes,
      reserved: reserved.scratch_bytes,
      remaining: effective.scratch_bytes,
      unit: '',
      format: formatBytes,
      formatLimit: formatBytes,
    },
    {
      key: 'home',
      label: 'Home',
      limit: limits.home_bytes,
      used: usage.home_bytes,
      reserved: reserved.home_bytes,
      remaining: effective.home_bytes,
      unit: '',
      format: formatBytes,
      formatLimit: formatBytes,
    },
  ]
}

function isUnknown(value: number | null | undefined): boolean {
  return value === null || value === undefined
}

function suffix(row: QuotaRow): string | null {
  if (row.key === 'gpu-standard' || row.key === 'gpu-premium') return 'GPUs'
  if (row.key === 'workspaces') return 'workspaces'
  return null
}

export function QuotaGrid({ view }: { view: UsageView }) {
  const rows = rowsFor(view)
  const unknownUsage = view.usage_source === 'unknown'
  const mixed = view.usage_source === 'mixed'

  return (
    <div className="quota-block">
      {unknownUsage ? (
        <Alert tone="warning" title="Real usage is unavailable">
          The backend could not report live usage. Limits are still shown, but used and remaining values are not
          zero — they are unknown. Do not treat them as free capacity.
        </Alert>
      ) : null}
      {mixed ? (
        <Alert tone="warning" title="Partly reported usage">
          Some figures come from reported observations rather than the ledger. Treat remaining capacity as an
          estimate until the next reconciliation.
        </Alert>
      ) : null}
      {view.over_budget ? (
        <Alert tone="danger" title="Over budget">
          Usage plus reservations exceed at least one limit. New workspaces that need the exceeded resource will be
          refused by the backend; running workloads are not stopped automatically.
        </Alert>
      ) : null}
      <div className="quota-grid">
        {rows.map((row) => (
          <QuotaCard key={row.key} row={row} />
        ))}
      </div>
      <p className="quota-footnote">
        Limits come from your Lab entitlements; used is committed consumption; reserved is admitted but not yet
        committed capacity. Remaining is computed by the backend as limit − used − reserved.
      </p>
    </div>
  )
}

function QuotaCard({ row }: { row: QuotaRow }) {
  const noLimit = isUnknown(row.limit)
  const usedUnknown = isUnknown(row.used)
  return (
    <div className={`quota-card${noLimit ? ' quota-card-unset' : ''}`}>
      <div className="quota-head">
        <span className="quota-label">{row.label}</span>
        {noLimit ? <span className="quota-tag">Not configured</span> : null}
      </div>
      <p className="quota-value">
        {noLimit ? (
          NOT_CONFIGURED
        ) : isUnknown(row.remaining) ? (
          <Unknown />
        ) : (
          <>
            {row.formatLimit(row.remaining)}
            <span className="quota-value-suffix">{[suffix(row), 'left'].filter(Boolean).join(' ')}</span>
          </>
        )}
      </p>
      <dl className="quota-detail">
        <div>
          <dt>Limit</dt>
          <dd>{noLimit ? <span className="muted">Not configured</span> : row.formatLimit(row.limit)}</dd>
        </div>
        <div>
          <dt>Used</dt>
          <dd>{usedUnknown ? <Unknown /> : row.format(row.used)}</dd>
        </div>
        <div>
          <dt>Reserved</dt>
          <dd>{isUnknown(row.reserved) ? <Unknown /> : row.format(row.reserved)}</dd>
        </div>
      </dl>
    </div>
  )
}
