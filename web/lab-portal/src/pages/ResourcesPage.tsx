import { useMemo, useState } from 'react'
import type { GPUDevice, ResourceNode, SourceStatus } from '../api/resources-types'
import { useResourceSnapshot } from '../hooks/useResourceSnapshot'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import type { Tone } from '../components/ui'
import { formatBytes, formatCpu, formatDateTime } from '../lib/format'
import { copy, roleZh, sourceNameZh } from '../i18n/zh'

type RoleFilter = 'all' | ResourceNode['role']
type AllocationFilter = 'all' | GPUDevice['allocation']
type Effective = SourceStatus['status']

/** 来源自己声明的 fresh 不能覆盖本地时间：超过 fresh_until 即为过期。 */
export function effectiveStatus(source: SourceStatus, now: number): Effective {
  if (source.status !== 'fresh') return source.status
  if (!source.fresh_until) return 'unknown'
  const until = Date.parse(source.fresh_until)
  if (Number.isNaN(until)) return 'unknown'
  return until > now ? 'fresh' : 'stale'
}

function statusTone(status: Effective): Tone {
  switch (status) {
    case 'fresh':
      return 'success'
    case 'stale':
      return 'warning'
    case 'unavailable':
      return 'danger'
    default:
      return 'neutral'
  }
}

function statusLabel(status: Effective): string {
  switch (status) {
    case 'fresh':
      return copy.resources.sourceFresh
    case 'stale':
      return copy.resources.sourceStale
    case 'unavailable':
      return copy.resources.sourceUnavailable
    default:
      return copy.resources.sourceUnknown
  }
}

function sourceReason(source: SourceStatus): string | null {
  if (!source.reason_code) return null
  switch (source.reason_code) {
    case 'not_collected':
      return '尚未采集'
    case 'expired':
      return '数据超过有效期'
    case 'source_error':
      return '来源读取失败'
    case 'incomplete':
      return '数据不完整'
    case 'invalid_sample':
      return '样本不合法'
    default:
      return null
  }
}

function SourceChip({ name, source, now }: { name: string; source: SourceStatus; now: number }) {
  const status = effectiveStatus(source, now)
  return (
    <span className="source-chip">
      <span className="muted small">{name}</span>
      <Pill tone={statusTone(status)}>{statusLabel(status)}</Pill>
      <span className="muted small">{formatDateTime(source.observed_at)}</span>
      {sourceReason(source) ? <span className="muted small">· {sourceReason(source)}</span> : null}
    </span>
  )
}

export function ResourcesPage() {
  const state = useResourceSnapshot()
  const [role, setRole] = useState<RoleFilter>('all')
  const [model, setModel] = useState('all')
  const [allocation, setAllocation] = useState<AllocationFilter>('all')
  const [query, setQuery] = useState('')
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  const snapshot = state.data
  const now = state.now

  const models = useMemo(() => {
    const values = new Set<string>()
    for (const node of snapshot?.nodes ?? []) {
      for (const device of node.gpu_devices) {
        if (device.model) values.add(device.model)
      }
    }
    return [...values].sort()
  }, [snapshot])

  const nodes = useMemo(() => {
    if (!snapshot) return []
    const needle = query.trim().toLowerCase()
    return snapshot.nodes.filter((node) => {
      if (role !== 'all' && node.role !== role) return false
      if (needle && !node.name.toLowerCase().includes(needle)) return false
      if (model !== 'all' && !node.gpu_devices.some((device) => device.model === model)) return false
      if (allocation !== 'all' && !node.gpu_devices.some((device) => device.allocation === allocation)) return false
      return true
    })
  }, [snapshot, role, query, model, allocation])

  const globalStatus = snapshot
    ? {
        inventory: effectiveStatus(snapshot.sources.inventory, now),
        allocations: effectiveStatus(snapshot.sources.allocations, now),
        metrics: effectiveStatus(snapshot.sources.metrics, now),
        gpu_telemetry: effectiveStatus(snapshot.sources.gpu_telemetry, now),
      }
    : null
  const ok = {
    inventory: globalStatus?.inventory === 'fresh',
    allocations: globalStatus?.allocations === 'fresh',
    metrics: globalStatus?.metrics === 'fresh',
  }
  const anyStale = Boolean(globalStatus && Object.values(globalStatus).some((status) => status !== 'fresh'))
  const showStaleBanner = Boolean(snapshot && (state.error || anyStale))

  return (
    <>
      <PageHeader
        title={copy.resources.title}
        description={copy.resources.subtitle}
        actions={
          <button type="button" className="btn btn-ghost" onClick={state.reload} disabled={state.refreshing}>
            {state.refreshing ? copy.common.loading : copy.common.refresh}
          </button>
        }
      />

      {state.loading && !snapshot ? <Skeleton lines={6} /> : null}
      {state.error && !snapshot ? <ErrorState error={state.error} onRetry={state.reload} /> : null}

      {snapshot ? (
        <>
          {showStaleBanner ? (
            <Alert tone="warning" title={copy.resources.staleBanner}>
              {state.lastSuccessAt ? copy.resources.lastUpdated(formatDateTime(new Date(state.lastSuccessAt).toISOString())) : null}
            </Alert>
          ) : null}
          {anyStale ? (
            <Alert tone="warning" title={copy.resources.partialTitle}>
              {copy.resources.partialBody}
            </Alert>
          ) : null}

          <Section title={copy.resources.computeSummary} description={copy.resources.scopeNote}>
            <div className="resource-summary">
              <SummaryCard
                label={copy.resources.nodeCount}
                value={ok.inventory ? `${snapshot.summary.node_count} 个` : copy.common.unknown}
                sub={
                  ok.inventory
                    ? `${copy.resources.readyCount} ${snapshot.summary.ready_node_count} · ${copy.resources.eligibleCount} ${
                        snapshot.summary.eligible_node_count === null ? copy.common.unknown : snapshot.summary.eligible_node_count
                      }`
                    : undefined
                }
              />
              <SummaryCard
                label={copy.resources.gpuCount}
                value={
                  ok.inventory && snapshot.summary.physical_gpu_count !== null
                    ? `${snapshot.summary.physical_gpu_count} 张`
                    : copy.common.unknown
                }
                sub={
                  ok.allocations && snapshot.summary.allocated && snapshot.summary.remaining
                    ? `${copy.resources.allocated} ${snapshot.summary.allocated.gpu_cards} · ${copy.resources.remaining} ${snapshot.summary.remaining.gpu_cards}`
                    : `${copy.resources.allocated} ${copy.common.unknown}`
                }
              />
              <VectorCard
                label="CPU"
                capacity={snapshot.summary.capacity.cpu_millis}
                allocatable={snapshot.summary.allocatable.cpu_millis}
                allocated={snapshot.summary.allocated?.cpu_millis ?? null}
                remaining={snapshot.summary.remaining?.cpu_millis ?? null}
                usage={snapshot.summary.usage?.cpu_millis ?? null}
                capacityOk={ok.inventory}
                allocOk={ok.allocations}
                usageOk={ok.metrics}
                format={formatCpu}
              />
              <VectorCard
                label={copy.quota.memory}
                capacity={snapshot.summary.capacity.memory_bytes}
                allocatable={snapshot.summary.allocatable.memory_bytes}
                allocated={snapshot.summary.allocated?.memory_bytes ?? null}
                remaining={snapshot.summary.remaining?.memory_bytes ?? null}
                usage={snapshot.summary.usage?.memory_bytes ?? null}
                capacityOk={ok.inventory}
                allocOk={ok.allocations}
                usageOk={ok.metrics}
                format={formatBytes}
              />
            </div>
            <p className="quota-footnote">
              {copy.resources.allocatedNote} {copy.resources.remainingNote}
            </p>
            <div className="source-row">
              {(Object.keys(snapshot.sources) as Array<keyof typeof snapshot.sources>).map((key) => (
                <SourceChip key={key} name={sourceNameZh(key)} source={snapshot.sources[key]} now={now} />
              ))}
            </div>
            <p className="quota-footnote">
              {copy.common.timeZoneNote} {copy.common.generatedAt}：{formatDateTime(snapshot.generated_at)} · {copy.resources.pollNote}
            </p>
          </Section>

          {state.lastSuccessAt ? (
            <p className="muted small">
              {copy.resources.lastUpdated(formatDateTime(new Date(state.lastSuccessAt).toISOString()))}
            </p>
          ) : null}

          <Section title={copy.resources.nodesTitle} description={copy.resources.nodesDesc}>
            <div className="toolbar resources-filters">
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="搜索节点名称"
                aria-label="搜索节点名称"
              />
              <select value={role} onChange={(event) => setRole(event.target.value as RoleFilter)} aria-label={copy.resources.filterRole}>
                <option value="all">{copy.resources.filterRole}：全部</option>
                <option value="compute">计算节点</option>
                <option value="control">控制节点</option>
                <option value="storage">存储节点</option>
                <option value="other">其他</option>
              </select>
              <select value={model} onChange={(event) => setModel(event.target.value)} aria-label={copy.resources.filterModel}>
                <option value="all">{copy.resources.filterModel}：全部</option>
                {models.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
              <select
                value={allocation}
                onChange={(event) => setAllocation(event.target.value as AllocationFilter)}
                aria-label={copy.resources.filterAllocation}
              >
                <option value="all">{copy.resources.filterAllocation}：全部</option>
                <option value="allocated">已分配</option>
                <option value="unallocated">未分配</option>
                <option value="unknown">未知</option>
              </select>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => {
                  setRole('all')
                  setModel('all')
                  setAllocation('all')
                  setQuery('')
                }}
              >
                {copy.common.clearFilters}
              </button>
            </div>

            {nodes.length === 0 ? (
              <EmptyState title={copy.resources.emptyTitle} hint={copy.resources.emptyHint} />
            ) : (
              <div className="node-list">
                {nodes.map((node) => (
                  <NodeCard
                    key={node.name}
                    node={node}
                    now={now}
                    open={Boolean(expanded[node.name])}
                    onToggle={() => setExpanded((current) => ({ ...current, [node.name]: !current[node.name] }))}
                  />
                ))}
              </div>
            )}
          </Section>
        </>
      ) : null}
    </>
  )
}

function SummaryCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="summary-card">
      <span className="summary-label">{label}</span>
      <p className="summary-value">{value}</p>
      {sub ? <span className="muted small">{sub}</span> : null}
    </div>
  )
}

function VectorCard({
  label,
  capacity,
  allocatable,
  allocated,
  remaining,
  usage,
  capacityOk,
  allocOk,
  usageOk,
  format,
}: {
  label: string
  capacity: number
  allocatable: number
  allocated: number | null
  remaining: number | null
  usage: number | null
  capacityOk: boolean
  allocOk: boolean
  usageOk: boolean
  format: (value: number | null | undefined) => string
}) {
  return (
    <div className="summary-card summary-card-wide">
      <span className="summary-label">{label}</span>
      <dl className="summary-rows">
        <div>
          <dt>{copy.resources.capacity}</dt>
          <dd>{capacityOk ? format(capacity) : copy.common.unknown}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocatable}</dt>
          <dd>{capacityOk ? format(allocatable) : copy.common.unknown}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocated}</dt>
          <dd>{allocOk && allocated !== null ? format(allocated) : copy.common.unknown}</dd>
        </div>
        <div>
          <dt>{copy.resources.remaining}</dt>
          <dd>{allocOk && remaining !== null ? format(remaining) : copy.common.unknown}</dd>
        </div>
        <div>
          <dt>{copy.resources.usage}</dt>
          <dd>{usageOk && usage !== null ? format(usage) : copy.common.unknown}</dd>
        </div>
      </dl>
    </div>
  )
}

function NodeCard({ node, now, open, onToggle }: { node: ResourceNode; now: number; open: boolean; onToggle: () => void }) {
  const statuses = {
    inventory: effectiveStatus(node.sources.inventory, now),
    allocations: effectiveStatus(node.sources.allocations, now),
    metrics: effectiveStatus(node.sources.metrics, now),
    gpu_telemetry: effectiveStatus(node.sources.gpu_telemetry, now),
  }
  const invOk = statuses.inventory === 'fresh'
  const allocOk = statuses.allocations === 'fresh'
  const metricsOk = statuses.metrics === 'fresh'
  const staleTag = invOk && allocOk && metricsOk && statuses.gpu_telemetry === 'fresh' ? null : copy.resources.sourceStale

  const roleNote =
    node.role === 'compute'
      ? copy.resources.roleComputeNote
      : node.role === 'control'
        ? copy.resources.roleControlNote
        : copy.resources.roleStorageNote
  const eligibleText =
    node.workspace_eligible === null
      ? copy.resources.eligibilityUnknown
      : node.workspace_eligible
        ? copy.resources.eligible
        : copy.resources.notEligible

  return (
    <article className="node-card">
      <header className="node-head">
        <div>
          <h3>{node.name}</h3>
          <p className="muted small">
            {roleZh(node.role)} · {roleNote} · {eligibleText}
          </p>
        </div>
        <div className="node-badges">
          <Pill tone={node.ready === true ? 'success' : node.ready === false ? 'danger' : 'neutral'}>
            {node.ready === true ? copy.resources.ready : node.ready === false ? copy.resources.notReady : copy.resources.unknownReady}
          </Pill>
          {staleTag ? <Pill tone="warning">{staleTag}</Pill> : null}
          {node.cordoned ? <Pill tone="warning">{copy.resources.cordoned}</Pill> : null}
          <button type="button" className="btn btn-small btn-ghost" onClick={onToggle} aria-expanded={open}>
            {open ? copy.resources.collapse : copy.resources.expand}
          </button>
        </div>
      </header>

      <div className="node-metrics">
        <NodeMetric
          label={copy.quota.cpu}
          lines={[
            [copy.resources.allocatable, invOk ? formatCpu(node.allocatable.cpu_millis) : copy.common.unknown],
            [copy.resources.allocated, allocOk && node.allocated ? formatCpu(node.allocated.cpu_millis) : copy.common.unknown],
            [copy.resources.remaining, allocOk && node.remaining ? formatCpu(node.remaining.cpu_millis) : copy.common.unknown],
            [copy.resources.usage, metricsOk && node.usage ? formatCpu(node.usage.cpu_millis) : copy.common.unknown],
          ]}
        />
        <NodeMetric
          label={copy.quota.memory}
          lines={[
            [copy.resources.allocatable, invOk ? formatBytes(node.allocatable.memory_bytes) : copy.common.unknown],
            [copy.resources.allocated, allocOk && node.allocated ? formatBytes(node.allocated.memory_bytes) : copy.common.unknown],
            [copy.resources.remaining, allocOk && node.remaining ? formatBytes(node.remaining.memory_bytes) : copy.common.unknown],
            [copy.resources.usage, metricsOk && node.usage ? formatBytes(node.usage.memory_bytes) : copy.common.unknown],
          ]}
        />
        <NodeMetric
          label="GPU"
          lines={[
            [
              copy.resources.gpuCount,
              invOk && node.physical_gpu_count !== null ? `${node.physical_gpu_count} 张` : copy.common.unknown,
            ],
            [copy.resources.allocated, allocOk && node.allocated ? `${node.allocated.gpu_cards} 张` : copy.common.unknown],
            [copy.resources.remaining, allocOk && node.remaining ? `${node.remaining.gpu_cards} 张` : copy.common.unknown],
            [copy.resources.allocatable, invOk ? `${node.allocatable.gpu_cards} 张` : copy.common.unknown],
          ]}
        />
      </div>

      {open ? <GpuDetails node={node} now={now} /> : null}
    </article>
  )
}

function NodeMetric({ label, lines }: { label: string; lines: Array<[string, string]> }) {
  return (
    <div className="node-metric">
      <span className="summary-label">{label}</span>
      <dl className="summary-rows">
        {lines.map(([term, value]) => (
          <div key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function GpuDetails({ node, now }: { node: ResourceNode; now: number }) {
  const invOk = effectiveStatus(node.sources.inventory, now) === 'fresh'
  const telemetryOk = effectiveStatus(node.sources.gpu_telemetry, now) === 'fresh'
  const complete = node.gpu_devices_complete && telemetryOk

  return (
    <div className="gpu-details">
      <div className="gpu-head">
        <h4>{copy.resources.gpuDevices}</h4>
        {!complete ? <Pill tone="warning">{copy.resources.gpuDevicesIncomplete}</Pill> : null}
        {!telemetryOk ? <span className="muted small">{copy.resources.telemetryStale}</span> : null}
      </div>
      {node.gpu_devices.length === 0 ? (
        <p className="muted">{node.physical_gpu_count && node.physical_gpu_count > 0 ? copy.resources.gpuUnknown : copy.resources.noGpu}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table gpu-table">
            <thead>
              <tr>
                <th scope="col">{copy.resources.colIndex}</th>
                <th scope="col">{copy.resources.colModel}</th>
                <th scope="col">{copy.resources.colMemory}</th>
                <th scope="col">{copy.resources.colMemoryUsed}</th>
                <th scope="col">{copy.resources.colUtil}</th>
                <th scope="col">{copy.resources.colAllocation}</th>
                <th scope="col">{copy.resources.colPermission}</th>
              </tr>
            </thead>
            <tbody>
              {node.gpu_devices.map((device) => (
                <tr key={device.index}>
                  <td>{device.index}</td>
                  <td>{invOk ? (device.model ?? copy.resources.modelUnknown) : copy.common.unknown}</td>
                  <td>
                    {invOk && device.memory_total_bytes !== null ? formatBytes(device.memory_total_bytes) : copy.common.unknown}
                  </td>
                  <td>
                    {telemetryOk && device.memory_used_bytes !== null ? formatBytes(device.memory_used_bytes) : copy.common.unknown}
                  </td>
                  <td>
                    {telemetryOk && device.utilization_percent !== null
                      ? copy.resources.percent(device.utilization_percent)
                      : copy.common.unknown}
                  </td>
                  <td>
                    {telemetryOk ? (
                      <Pill
                        tone={device.allocation === 'allocated' ? 'warning' : device.allocation === 'unallocated' ? 'success' : 'neutral'}
                      >
                        {device.allocation === 'allocated'
                          ? copy.resources.allocationAllocated
                          : device.allocation === 'unallocated'
                            ? copy.resources.allocationUnallocated
                            : copy.resources.allocationUnknown}
                      </Pill>
                    ) : (
                      copy.common.unknown
                    )}
                  </td>
                  <td>{invOk ? (device.permission_label ?? copy.resources.permissionUnknown) : copy.common.unknown}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {telemetryOk && node.gpu_devices.some((device) => device.allocation === 'allocated' && device.utilization_percent === 0) ? (
        <p className="quota-footnote">{copy.resources.zeroAllocatedNote}</p>
      ) : null}
      <div className="source-row">
        {(Object.keys(node.sources) as Array<keyof typeof node.sources>).map((key) => (
          <SourceChip key={key} name={sourceNameZh(key)} source={node.sources[key]} now={now} />
        ))}
      </div>
    </div>
  )
}
