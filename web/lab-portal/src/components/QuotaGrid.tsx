import type { UsageView } from '../api/types'
import { formatBytes, formatCount, formatCountLimit, formatCpu, formatCpuLimit, NOT_CONFIGURED } from '../lib/format'
import { copy } from '../i18n/zh'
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
      label: copy.quota.cpu,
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
      label: copy.quota.memory,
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
      label: copy.quota.gpuStandard,
      limit: limits.gpu_standard,
      used: usage.gpu_standard,
      reserved: reserved.gpu_standard,
      remaining: effective.gpu_standard,
      unit: copy.quota.gpus,
      format: (value) => formatCount(value),
      formatLimit: formatCountLimit,
    },
    {
      key: 'gpu-premium',
      label: copy.quota.gpuPremium,
      limit: limits.gpu_premium,
      used: usage.gpu_premium,
      reserved: reserved.gpu_premium,
      remaining: effective.gpu_premium,
      unit: copy.quota.gpus,
      format: (value) => formatCount(value),
      formatLimit: formatCountLimit,
    },
    {
      key: 'workspaces',
      label: copy.quota.workspaces,
      limit: limits.max_workspaces,
      used: usage.workspaces,
      reserved: reserved.workspaces,
      remaining: effective.workspaces,
      unit: copy.quota.workspacesUnit,
      format: (value) => formatCount(value),
      formatLimit: formatCountLimit,
    },
    {
      key: 'scratch',
      label: copy.quota.scratch,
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
      label: copy.quota.home,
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
  if (row.key === 'gpu-standard' || row.key === 'gpu-premium') return copy.quota.gpus
  if (row.key === 'workspaces') return copy.quota.workspacesUnit
  return null
}

export function QuotaGrid({ view }: { view: UsageView }) {
  const rows = rowsFor(view)
  const unknownUsage = view.usage_source === 'unknown'
  const mixed = view.usage_source === 'mixed'

  return (
    <div className="quota-block">
      {unknownUsage ? (
        <Alert tone="warning" title={copy.quota.unknownTitle}>
          {copy.quota.unknownBody}
        </Alert>
      ) : null}
      {mixed ? (
        <Alert tone="warning" title={copy.quota.mixedTitle}>
          {copy.quota.mixedBody}
        </Alert>
      ) : null}
      {view.over_budget ? (
        <Alert tone="danger" title={copy.quota.overTitle}>
          {copy.quota.overBody}
        </Alert>
      ) : null}
      <div className="quota-grid">
        {rows.map((row) => (
          <QuotaCard key={row.key} row={row} />
        ))}
      </div>
      <p className="quota-footnote">{copy.quota.footnote}</p>
    </div>
  )
}

function QuotaCard({ row }: { row: QuotaRow }) {
  const noLimit = isUnknown(row.limit)
  const zeroLimit = row.limit === 0
  const usedUnknown = isUnknown(row.used)
  // Scratch 本轮未开放，不是“空盘”。
  const scratchDisabled = row.key === 'scratch'
  const barKnown = !scratchDisabled && !noLimit && !zeroLimit && !usedUnknown && !isUnknown(row.reserved) && typeof row.limit === 'number' && row.limit > 0
  const usedPct = barKnown ? Math.max(0, Math.min(100, (Number(row.used) / Number(row.limit)) * 100)) : 0
  const reservedPct = barKnown ? Math.max(0, Math.min(100 - usedPct, (Number(row.reserved) / Number(row.limit)) * 100)) : 0
  return (
    <div className={`quota-card${noLimit || zeroLimit || scratchDisabled ? ' quota-card-unset' : ''}`}>
      <div className="quota-head">
        <span className="quota-label">{row.label}</span>
        {scratchDisabled ? <span className="quota-tag">{copy.quota.notOpen}</span> : null}
        {!scratchDisabled && zeroLimit ? <span className="quota-tag">{copy.quota.notOpen}</span> : null}
        {!scratchDisabled && !zeroLimit && noLimit ? <span className="quota-tag">{copy.common.notConfigured}</span> : null}
      </div>
      <p className="quota-value">
        {scratchDisabled ? (
          copy.quota.notEnabledPilot
        ) : zeroLimit ? (
          copy.quota.notOpen
        ) : noLimit ? (
          NOT_CONFIGURED
        ) : isUnknown(row.remaining) ? (
          <Unknown />
        ) : (
          <>
            {row.formatLimit(row.remaining)}
            <span className="quota-value-suffix">{[suffix(row), copy.quota.left].filter(Boolean).join(' ')}</span>
          </>
        )}
      </p>
      {!scratchDisabled && !noLimit && !zeroLimit ? (
        barKnown ? (
          <div className="quota-meter" aria-label={`${row.label}：已用与启动中预留占上限`} role="img">
            <span className="quota-meter-used" style={{ width: `${usedPct}%` }} />
            <span className="quota-meter-reserved" style={{ width: `${reservedPct}%` }} />
          </div>
        ) : (
          <div className="quota-meter quota-meter-unknown" role="img" aria-label={`${row.label}：用量待采集`}>
            <span className="quota-meter-pending" />
          </div>
        )
      ) : null}
      <dl className="quota-detail">
        <div>
          <dt>{copy.quota.limit}</dt>
          <dd>
            {scratchDisabled ? (
              <span className="muted">{copy.quota.notEnabledPilot}</span>
            ) : zeroLimit ? (
              <span className="muted">{copy.quota.notOpen}</span>
            ) : noLimit ? (
              <span className="muted">{copy.common.notConfigured}</span>
            ) : (
              row.formatLimit(row.limit)
            )}
          </dd>
        </div>
        <div>
          <dt>{copy.quota.used}</dt>
          <dd>{scratchDisabled || usedUnknown ? <span className="muted">—</span> : row.format(row.used)}</dd>
        </div>
        <div>
          <dt>{copy.quota.reserved}</dt>
          <dd>{scratchDisabled || isUnknown(row.reserved) ? <span className="muted">—</span> : row.format(row.reserved)}</dd>
        </div>
      </dl>
    </div>
  )
}
