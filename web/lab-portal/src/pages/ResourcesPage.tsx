import { useMemo, useState } from 'react'
import type { GPUDevice, ResourceNode, SourceStatus } from '../api/resources-types'
import { useResourceSnapshot } from '../hooks/useResourceSnapshot'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import type { Tone } from '../components/ui'
import { Meter } from '../components/Meter'
import { formatBytes, formatCpu, formatDateTime } from '../lib/format'
import { copy, roleZh, sourceNameZh } from '../i18n/zh'

type RoleFilter = 'all' | ResourceNode['role']
type AllocationFilter = 'all' | GPUDevice['allocation']
type Effective = SourceStatus['status']

/** 来源自己声明的 fresh 不能覆盖本地时间：超过 fresh_until 即为过期。 */
export function gpuPresence(
  node: ResourceNode,
  inventory: Effective,
  telemetry: Effective,
): "none" | "present" | "unknown" {
  if (node.physical_gpu_count === 0) return "none"
  if (node.physical_gpu_count !== null && node.physical_gpu_count > 0) return "present"
  // 真实控制节点形状：GPU 容量/可分配为 0、physical null、逐卡空、遥测 unknown。
  // 仅该已知无 GPU 的形状隐藏；计算节点同样形状仍视为 unknown（可能驱动失联）。
  const zeroCapacity =
    node.capacity.gpu_cards === 0 && node.allocatable.gpu_cards === 0 && node.gpu_devices.length === 0
  if (node.role === "control" && inventory === "fresh" && telemetry === "unknown" && zeroCapacity) return "none"
  return "unknown"
}

export function gpuPermissionLabel(permission: string | null | undefined, inventoryOk: boolean): string {
  if (!inventoryOk) return copy.resources.allocationUnknown
  return permission?.trim() || copy.resources.permissionUnclassified
}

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

function gpuTelemetryText(status: Effective): string {
  switch (status) {
    case 'stale':
      return copy.resources.telemetryStale
    case 'unavailable':
      return copy.resources.telemetryUnavailable
    case 'unknown':
      return copy.resources.telemetryUnknown
    default:
      return ''
  }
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
      for (const device of node.gpu_devices) if (device.model) values.add(device.model)
    }
    return [...values].sort()
  }, [snapshot])

  const roles = useMemo(() => {
    const values = new Set<ResourceNode['role']>()
    for (const node of snapshot?.nodes ?? []) values.add(node.role)
    return [...values]
  }, [snapshot])

  const gpuGroups = useMemo(() => {
    const counts = new Map<string, number>()
    for (const node of snapshot?.nodes ?? []) {
      for (const device of node.gpu_devices) {
        if (device.model) counts.set(device.model, (counts.get(device.model) ?? 0) + 1)
      }
    }
    return [...counts.entries()].sort(([a], [b]) => a.localeCompare(b))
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
  const coreStatuses = globalStatus ? [globalStatus.inventory, globalStatus.allocations, globalStatus.metrics] : []
  const anyStale = Boolean(globalStatus && coreStatuses.includes('stale'))
  const anyUnavailable = Boolean(globalStatus && coreStatuses.includes('unavailable'))
  const anyUnknown = Boolean(globalStatus && coreStatuses.includes('unknown'))
  const gpuStatus = globalStatus?.gpu_telemetry
  const gpuStale = gpuStatus === 'stale'
  const showStaleBanner = Boolean(snapshot && (state.error || anyStale || gpuStale))
  const partialTitle = anyUnavailable ? copy.resources.partialUnavailableTitle : copy.resources.partialPendingTitle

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
          {anyUnavailable || anyUnknown || (gpuStatus && gpuStatus !== 'fresh') ? (
            <Alert tone="warning" title={partialTitle}>
              {copy.resources.partialBody}
            </Alert>
          ) : null}

          <Section title={copy.resources.computeSummary} description={copy.resources.scopeNote}>
            <div className="resource-summary">
              <SummaryCard
                label={copy.resources.nodeCount}
                value={ok.inventory ? `${snapshot.summary.node_count} 个` : copy.resources.pendingCollection}
                sub={
                  ok.inventory
                    ? `${copy.resources.readyCount} ${snapshot.summary.ready_node_count} · ${copy.resources.eligibleCount} ${
                        snapshot.summary.eligible_node_count === null ? copy.common.unknown : snapshot.summary.eligible_node_count
                      }`
                    : undefined
                }
              />
              <SummaryCard
                label={copy.resources.gpuOverview}
                value={
                  ok.inventory && snapshot.summary.physical_gpu_count !== null
                    ? `${snapshot.summary.physical_gpu_count} 张`
                    : copy.resources.pendingCollection
                }
                sub={
                  ok.allocations && snapshot.summary.allocated && snapshot.summary.remaining
                    ? `${copy.resources.allocated} ${snapshot.summary.allocated.gpu_cards} · ${copy.resources.remaining} ${snapshot.summary.remaining.gpu_cards}`
                    : `${copy.resources.allocated} ${copy.resources.pendingCollection}`
                }
              />
              {gpuGroups.length > 0 ? (
                gpuGroups.map(([name, count]) => (
                  <SummaryCard key={name} label={copy.resources.gpuModelRegistered} value={`${name} × ${count}`} sub={copy.resources.byInventoryModel} />
                ))
              ) : (
                <SummaryCard label={copy.resources.gpuModelRegistered} value={copy.resources.hardwarePending} />
              )}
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
                {roles.map((item) => (
                  <option key={item} value={item}>
                    {roleZh(item)}
                  </option>
                ))}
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
  const presence = gpuPresence(node, statuses.inventory, statuses.gpu_telemetry)
  const gpuConfirmedNone = presence === "none"
  const core = [statuses.inventory, statuses.allocations, statuses.metrics]
  const severity: 'stale' | 'unavailable' | 'unknown' | null = core.includes('stale')
    ? 'stale'
    : core.includes('unavailable')
      ? 'unavailable'
      : core.includes('unknown')
        ? 'unknown'
        : null

  const roleNote =
    node.role === 'compute'
      ? copy.resources.roleComputeNote
      : node.role === 'control'
        ? copy.resources.roleControlNote
        : copy.resources.roleOtherNote
  const eligibleText =
    node.workspace_eligible === true
      ? copy.resources.eligible
      : node.workspace_eligible === null
        ? copy.resources.eligibilityUnknown
        : copy.resources.notEligible
  const headerNote =
    node.workspace_eligible === false
      ? node.role === 'control'
        ? roleNote
        : copy.resources.notEligible
      : `${roleNote} · ${eligibleText}`

  return (
    <article className="node-card">
      <header className="node-head">
        <div>
          <h3>{node.name}</h3>
          <p className="muted small">
            {roleZh(node.role)} · {headerNote}
          </p>
        </div>
        <div className="node-badges">
          <Pill tone={node.ready === true ? 'success' : node.ready === false ? 'danger' : 'neutral'}>
            {node.ready === true ? copy.resources.ready : node.ready === false ? copy.resources.notReady : copy.resources.unknownReady}
          </Pill>
          {severity ? (
            <Pill tone={severity === 'stale' ? 'warning' : severity === 'unavailable' ? 'danger' : 'neutral'}>
              {severity === 'stale'
                ? copy.resources.sourceStale
                : severity === 'unavailable'
                  ? copy.resources.sourceUnavailable
                  : copy.resources.pendingCollection}
            </Pill>
          ) : null}
          {node.cordoned ? <Pill tone="warning">{copy.resources.cordoned}</Pill> : null}
          {presence !== "none" ? (
            <button type="button" className="btn btn-small btn-ghost" onClick={onToggle} aria-expanded={open}>
              {open ? copy.resources.collapse : copy.resources.expand}
            </button>
          ) : null}
        </div>
      </header>

      <div className="node-metrics">
        <NodeResource
          label={copy.quota.cpu}
          capacity={node.capacity.cpu_millis}
          allocatable={node.allocatable.cpu_millis}
          allocated={node.allocated?.cpu_millis ?? null}
          remaining={node.remaining?.cpu_millis ?? null}
          usage={node.usage?.cpu_millis ?? null}
          inventoryOk={invOk}
          allocOk={allocOk}
          usageOk={metricsOk}
          format={formatCpu}
        />
        <NodeResource
          label={copy.quota.memory}
          capacity={node.capacity.memory_bytes}
          allocatable={node.allocatable.memory_bytes}
          allocated={node.allocated?.memory_bytes ?? null}
          remaining={node.remaining?.memory_bytes ?? null}
          usage={node.usage?.memory_bytes ?? null}
          inventoryOk={invOk}
          allocOk={allocOk}
          usageOk={metricsOk}
          format={formatBytes}
        />
        {!gpuConfirmedNone ? (
          <NodeGpuSummary node={node} invOk={invOk} allocOk={allocOk} now={now} />
        ) : null}
      </div>

      {open && presence !== "none" ? <GpuDetails node={node} now={now} /> : null}
    </article>
  )
}

function NodeResource({
  label,
  capacity,
  allocatable,
  allocated,
  remaining,
  usage,
  inventoryOk,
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
  inventoryOk: boolean
  allocOk: boolean
  usageOk: boolean
  format: (value: number | null | undefined) => string
}) {
  return (
    <div className="node-metric">
      <span className="summary-label">{label}</span>
      <dl className="summary-rows">
        <div>
          <dt>{copy.resources.capacity}</dt>
          <dd>{inventoryOk ? format(capacity) : copy.resources.pendingCollection}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocatable}</dt>
          <dd>{inventoryOk ? format(allocatable) : copy.resources.pendingCollection}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocated}</dt>
          <dd>{allocOk && allocated !== null ? format(allocated) : copy.resources.pendingCollection}</dd>
        </div>
        <div>
          <dt>{copy.resources.remaining}</dt>
          <dd>{allocOk && remaining !== null ? format(remaining) : copy.resources.pendingCollection}</dd>
        </div>
      </dl>
      <Meter
        label={copy.resources.schedulingMeter}
        value={allocOk ? allocated : null}
        max={inventoryOk ? allocatable : null}
        format={(value) => format(value)}
        unknown={copy.resources.allocationUnknown}
      />
      <Meter
        label={copy.resources.measuredMeter}
        value={usageOk ? usage : null}
        max={inventoryOk ? capacity : null}
        format={(value) => format(value)}
        unknown={copy.resources.allocationUnknown}
      />
      <p className="quota-footnote">{copy.resources.requestsNote}</p>
    </div>
  )
}

function NodeGpuSummary({ node, invOk, allocOk, now }: { node: ResourceNode; invOk: boolean; allocOk: boolean; now: number }) {
  const status = effectiveStatus(node.sources.gpu_telemetry, now)
  return (
    <div className="node-metric">
      <span className="summary-label">GPU</span>
      <dl className="summary-rows">
        <div>
          <dt>{copy.resources.gpuCount}</dt>
          <dd>{invOk && node.physical_gpu_count !== null ? `${node.physical_gpu_count} 张` : copy.resources.pendingCollection}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocated}</dt>
          <dd>{allocOk && node.allocated ? `${node.allocated.gpu_cards} 张` : copy.resources.pendingCollection}</dd>
        </div>
        <div>
          <dt>{copy.resources.remaining}</dt>
          <dd>{allocOk && node.remaining ? `${node.remaining.gpu_cards} 张` : copy.resources.pendingCollection}</dd>
        </div>
      </dl>
      <Meter
        label={copy.resources.schedulingMeter}
        value={allocOk && node.allocated ? node.allocated.gpu_cards : null}
        max={invOk ? node.physical_gpu_count : null}
        format={(value) => `${value} 张`}
        unknown={copy.resources.allocationUnknown}
      />
      {status !== 'fresh' ? <p className="quota-footnote">{gpuTelemetryText(status)}</p> : null}
    </div>
  )
}

function GpuDetails({ node, now }: { node: ResourceNode; now: number }) {
  const invOk = effectiveStatus(node.sources.inventory, now) === 'fresh'
  const telemetry = effectiveStatus(node.sources.gpu_telemetry, now)
  const telemetryOk = telemetry === 'fresh'
  const complete = node.gpu_devices_complete && telemetryOk
  const confirmedNone = invOk && node.physical_gpu_count === 0
  if (confirmedNone) return null

  return (
    <div className="gpu-details">
      <div className="gpu-head">
        <h4>{copy.resources.gpuDevices}</h4>
        {!complete ? <Pill tone={telemetry === 'unavailable' ? 'danger' : 'warning'}>{copy.resources.gpuDevicesIncomplete}</Pill> : null}
        {telemetry !== 'fresh' ? <span className="muted small">{gpuTelemetryText(telemetry)}</span> : null}
      </div>
      {node.gpu_devices.length === 0 ? (
        <p className="muted">{invOk && node.physical_gpu_count === 0 ? copy.resources.noGpu : copy.resources.gpuUnknown}</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table gpu-table">
            <thead>
              <tr>
                <th scope="col">{copy.resources.colIndex}</th>
                <th scope="col">{copy.resources.colModel}</th>
                <th scope="col">{copy.resources.colMemory}</th>
                <th scope="col">{copy.resources.colUtil}</th>
                <th scope="col">{copy.resources.colAllocation}</th>
                <th scope="col">{copy.resources.colPermission}</th>
              </tr>
            </thead>
            <tbody>
              {node.gpu_devices.map((device) => (
                <tr key={device.index}>
                  <td>{device.index}</td>
                  <td>{invOk ? (device.model ?? copy.resources.modelUnknown) : copy.resources.allocationUnknown}</td>
                  <td>
                    <Meter
                      label={copy.resources.vramMeter}
                      value={telemetryOk ? device.memory_used_bytes : null}
                      max={invOk ? device.memory_total_bytes : null}
                      format={formatBytes}
                      compact
                      unknown={copy.resources.allocationUnknown}
                    />
                  </td>
                  <td>
                    <Meter
                      label={copy.resources.utilMeter}
                      value={telemetryOk ? device.utilization_percent : null}
                      max={telemetryOk ? 100 : null}
                      format={(value) => `${value}%`}
                      compact
                      unknown={copy.resources.allocationUnknown}
                    />
                  </td>
                  <td>
                    {telemetryOk ? (
                      <>
                      <Pill
                        tone={device.allocation === 'allocated' ? 'warning' : device.allocation === 'unallocated' ? 'success' : 'neutral'}
                      >
                        {device.allocation === 'allocated'
                          ? copy.resources.allocationAllocated
                          : device.allocation === 'unallocated'
                            ? copy.resources.allocationUnallocated
                            : copy.resources.allocationUnconfirmed}
                      </Pill>
                      {device.allocation === 'allocated' && device.workspace_name ? <div className="cell-sub">工作区：{device.workspace_name}</div> : null}
                      </>
                    ) : (
                      copy.resources.allocationUnknown
                    )}
                  </td>
                  <td>{gpuPermissionLabel(device.permission_label, invOk)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {telemetryOk && node.gpu_devices.some((device) => device.allocation === 'allocated' && device.utilization_percent === 0) ? (
        <p className="quota-footnote">{copy.resources.zeroAllocatedNote}</p>
      ) : null}
      {node.gpu_devices.some((device) => device.allocation === 'unknown') ? (
        <p className="quota-footnote">{copy.resources.allocationUnknownNote}</p>
      ) : null}
      <div className="source-row">
        {(Object.keys(node.sources) as Array<keyof typeof node.sources>).map((key) => (
          <SourceChip key={key} name={sourceNameZh(key)} source={node.sources[key]} now={now} />
        ))}
      </div>
    </div>
  )
}
