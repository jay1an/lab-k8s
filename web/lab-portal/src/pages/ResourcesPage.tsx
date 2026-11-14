import { useMemo, useState } from 'react'
import type { GPUDevice, ResourceNode, SourceStatus } from '../api/resources-types'
import { useResourceSnapshot } from '../hooks/useResourceSnapshot'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Section, Skeleton } from '../components/ui'
import type { Tone } from '../components/ui'
import { formatBytes, formatCpu, formatDateTime } from '../lib/format'
import { copy, roleZh, sourceNameZh } from '../i18n/zh'

type RoleFilter = 'all' | ResourceNode['role']
type AllocationFilter = 'all' | GPUDevice['allocation']

function sourceTone(status: SourceStatus['status']): Tone {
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

function sourceStatusLabel(status: SourceStatus['status']): string {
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

function SourceChip({ name, source }: { name: string; source: SourceStatus }) {
  return (
    <span className="source-chip">
      <span className="muted small">{name}</span>
      <Pill tone={sourceTone(source.status)}>{sourceStatusLabel(source.status)}</Pill>
      <span className="muted small">{formatDateTime(source.observed_at)}</span>
    </span>
  )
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

export function ResourcesPage() {
  const state = useResourceSnapshot()
  const [role, setRole] = useState<RoleFilter>('all')
  const [model, setModel] = useState('all')
  const [allocation, setAllocation] = useState<AllocationFilter>('all')
  const [query, setQuery] = useState('')
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  const snapshot = state.data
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

  const hasPartial = snapshot
    ? Object.values(snapshot.sources).some((source) => source.status !== 'fresh')
    : false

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
          {state.error ? (
            <Alert tone="warning" title={copy.resources.staleBanner}>
              {state.lastSuccessAt ? copy.resources.lastUpdated(formatDateTime(new Date(state.lastSuccessAt).toISOString())) : null}
            </Alert>
          ) : null}
          {hasPartial ? (
            <Alert tone="warning" title={copy.resources.partialTitle}>
              {copy.resources.partialBody}
            </Alert>
          ) : null}

          <Section title={copy.resources.computeSummary} description={copy.resources.scopeNote}>
            <div className="resource-summary">
              <SummaryCard
                label={copy.resources.nodeCount}
                value={`${snapshot.summary.node_count} 个`}
                sub={`${copy.resources.readyCount} ${snapshot.summary.ready_node_count} · ${copy.resources.eligibleCount} ${
                  snapshot.summary.eligible_node_count === null ? copy.common.unknown : snapshot.summary.eligible_node_count
                }`}
              />
              <SummaryCard
                label={copy.resources.gpuCount}
                value={snapshot.summary.physical_gpu_count === null ? copy.common.unknown : `${snapshot.summary.physical_gpu_count} 张`}
                sub={`${copy.resources.allocated} ${
                  snapshot.summary.allocated === null ? copy.common.unknown : snapshot.summary.allocated.gpu_cards
                } · ${copy.resources.remaining} ${
                  snapshot.summary.remaining === null ? copy.common.unknown : snapshot.summary.remaining.gpu_cards
                }`}
              />
              <VectorCard
                label="CPU"
                capacity={snapshot.summary.capacity.cpu_millis}
                allocatable={snapshot.summary.allocatable.cpu_millis}
                allocated={snapshot.summary.allocated?.cpu_millis ?? null}
                remaining={snapshot.summary.remaining?.cpu_millis ?? null}
                usage={snapshot.summary.usage?.cpu_millis ?? null}
                format={formatCpu}
              />
              <VectorCard
                label={copy.quota.memory}
                capacity={snapshot.summary.capacity.memory_bytes}
                allocatable={snapshot.summary.allocatable.memory_bytes}
                allocated={snapshot.summary.allocated?.memory_bytes ?? null}
                remaining={snapshot.summary.remaining?.memory_bytes ?? null}
                usage={snapshot.summary.usage?.memory_bytes ?? null}
                format={formatBytes}
              />
            </div>
            <p className="quota-footnote">
              {copy.resources.allocatedNote} {copy.resources.remainingNote}
            </p>
            <div className="source-row">
              {(Object.keys(snapshot.sources) as Array<keyof typeof snapshot.sources>).map((key) => (
                <SourceChip key={key} name={sourceNameZh(key)} source={snapshot.sources[key]} />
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
  format,
}: {
  label: string
  capacity: number | null
  allocatable: number | null
  allocated: number | null
  remaining: number | null
  usage: number | null
  format: (value: number | null | undefined) => string
}) {
  return (
    <div className="summary-card summary-card-wide">
      <span className="summary-label">{label}</span>
      <dl className="summary-rows">
        <div>
          <dt>{copy.resources.capacity}</dt>
          <dd>{capacity === null ? copy.common.unknown : format(capacity)}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocatable}</dt>
          <dd>{allocatable === null ? copy.common.unknown : format(allocatable)}</dd>
        </div>
        <div>
          <dt>{copy.resources.allocated}</dt>
          <dd>{allocated === null ? copy.common.unknown : format(allocated)}</dd>
        </div>
        <div>
          <dt>{copy.resources.remaining}</dt>
          <dd>{remaining === null ? copy.common.unknown : format(remaining)}</dd>
        </div>
        <div>
          <dt>{copy.resources.usage}</dt>
          <dd>{usage === null ? copy.common.unknown : format(usage)}</dd>
        </div>
      </dl>
    </div>
  )
}

function NodeCard({ node, open, onToggle }: { node: ResourceNode; open: boolean; onToggle: () => void }) {
  const roleNote = node.role_note ?? (node.role === 'compute' ? copy.resources.roleComputeNote : node.role === 'control' ? copy.resources.roleControlNote : copy.resources.roleStorageNote)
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
            [copy.resources.allocatable, formatCpu(node.allocatable.cpu_millis)],
            [copy.resources.allocated, node.allocated === null ? copy.common.unknown : formatCpu(node.allocated.cpu_millis)],
            [copy.resources.remaining, node.remaining === null ? copy.common.unknown : formatCpu(node.remaining.cpu_millis)],
            [copy.resources.usage, node.usage === null ? copy.common.unknown : formatCpu(node.usage.cpu_millis)],
          ]}
        />
        <NodeMetric
          label={copy.quota.memory}
          lines={[
            [copy.resources.allocatable, formatBytes(node.allocatable.memory_bytes)],
            [copy.resources.allocated, node.allocated === null ? copy.common.unknown : formatBytes(node.allocated.memory_bytes)],
            [copy.resources.remaining, node.remaining === null ? copy.common.unknown : formatBytes(node.remaining.memory_bytes)],
            [copy.resources.usage, node.usage === null ? copy.common.unknown : formatBytes(node.usage.memory_bytes)],
          ]}
        />
        <NodeMetric
          label="GPU"
          lines={[
            [copy.resources.gpuCount, node.physical_gpu_count === null ? copy.common.unknown : `${node.physical_gpu_count} 张`],
            [copy.resources.allocated, node.allocated === null ? copy.common.unknown : `${node.allocated.gpu_cards} 张`],
            [copy.resources.remaining, node.remaining === null ? copy.common.unknown : `${node.remaining.gpu_cards} 张`],
            [copy.resources.allocatable, `${node.allocatable.gpu_cards} 张`],
          ]}
        />
      </div>

      {open ? <GpuDetails node={node} /> : null}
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

function GpuDetails({ node }: { node: ResourceNode }) {
  return (
    <div className="gpu-details">
      <div className="gpu-head">
        <h4>{copy.resources.gpuDevices}</h4>
        {!node.gpu_devices_complete ? <Pill tone="warning">{copy.resources.gpuDevicesIncomplete}</Pill> : null}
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
                  <td>{device.model ?? copy.resources.modelUnknown}</td>
                  <td>{device.memory_total_bytes === null ? copy.common.unknown : formatBytes(device.memory_total_bytes)}</td>
                  <td>{device.memory_used_bytes === null ? copy.common.unknown : formatBytes(device.memory_used_bytes)}</td>
                  <td>{device.utilization_percent === null ? copy.resources.percentUnknown : copy.resources.percent(device.utilization_percent)}</td>
                  <td>
                    <Pill tone={device.allocation === 'allocated' ? 'warning' : device.allocation === 'unallocated' ? 'success' : 'neutral'}>
                      {device.allocation === 'allocated'
                        ? copy.resources.allocationAllocated
                        : device.allocation === 'unallocated'
                          ? copy.resources.allocationUnallocated
                          : copy.resources.allocationUnknown}
                    </Pill>
                  </td>
                  <td>{device.permission_label ?? copy.resources.permissionUnknown}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {node.gpu_devices.some((device) => device.allocation === 'allocated' && device.utilization_percent === 0) ? (
        <p className="quota-footnote">{copy.resources.zeroAllocatedNote}</p>
      ) : null}
      <div className="source-row">
        {(Object.keys(node.sources) as Array<keyof typeof node.sources>).map((key) => {
          const source = node.sources[key]
          const reason = sourceReason(source)
          return (
            <span className="source-chip" key={key}>
              <span className="muted small">{sourceNameZh(key)}</span>
              <Pill tone={sourceTone(source.status)}>{sourceStatusLabel(source.status)}</Pill>
              <span className="muted small">{formatDateTime(source.observed_at)}</span>
              {reason ? <span className="muted small">· {reason}</span> : null}
            </span>
          )
        })}
      </div>
    </div>
  )
}
