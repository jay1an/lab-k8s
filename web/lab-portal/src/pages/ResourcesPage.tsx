import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { GPUDevice, ResourceNode, ResourceVector, Sources, SourceStatus } from '../api/resources-types'
import { useResourceSnapshot } from '../hooks/useResourceSnapshot'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Skeleton } from '../components/ui'
import type { Tone } from '../components/ui'
import { ChevronDown, Cpu, Gpu, MemoryStick, RefreshCw, SlidersHorizontal } from 'lucide-react'
import './overview.css'
import './resources.css'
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

export function ResourcesPage({ showAll = false }: { showAll?: boolean }) {
  const state = useResourceSnapshot()
  const [role, setRole] = useState<RoleFilter>('all')
  const [model, setModel] = useState('all')
  const [allocation, setAllocation] = useState<AllocationFilter>('all')
  const [filters, setFilters] = useState(false)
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
      if (node.role !== 'compute' || effectiveStatus(node.sources.inventory, now) !== 'fresh') continue
      for (const device of node.gpu_devices) {
        if (device.model) counts.set(device.model, (counts.get(device.model) ?? 0) + 1)
      }
    }
    return [...counts.entries()].sort(([a], [b]) => a.localeCompare(b))
  }, [snapshot, now])

  const nodes = useMemo(() => {
    if (!snapshot) return []
    const needle = query.trim().toLowerCase()
    return snapshot.nodes.filter((node) => {
      if (role !== 'all' && node.role !== role) return false
      if (needle && !node.name.toLowerCase().includes(needle)) return false
      if (model === 'all' && allocation === 'all') return true
      const inv = effectiveStatus(node.sources.inventory, now) === 'fresh'
      const alloc = effectiveStatus(node.sources.allocations, now) === 'fresh'
      return node.gpu_devices.some(device => (model === 'all' || (inv && device.model === model)) &&
        (allocation === 'all' || (alloc ? device.allocation : 'unknown') === allocation))
    }).sort((a,b) => Number(b.role === 'compute') - Number(a.role === 'compute') || a.name.localeCompare(b.name))
  }, [snapshot, role, query, model, allocation, now])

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
  const partialTitle = anyUnavailable || gpuStatus === 'unavailable' ? copy.resources.partialUnavailableTitle : copy.resources.partialPendingTitle


  const summary = snapshot?.summary
  const applied = role !== 'all' || model !== 'all' || allocation !== 'all' || query.trim() !== ''
  const group = !applied && !showAll && nodes.some(n => n.role === 'compute')
  const primary = group ? nodes.filter(n => n.role === 'compute') : nodes
  const others = group ? nodes.filter(n => n.role !== 'compute') : []
  const cards = (items: ResourceNode[]) => <div className="machine-list">
    {items.map(n => <NodeCard node={n} key={n.name} now={now} open={!!expanded[n.name]}
      onToggle={()=>setExpanded(prev=>({...prev,[n.name]:!prev[n.name]}))} />)}
  </div>
  return <div className="desk machines">
    <PageHeader title={copy.resources.title} actions={<>
      {snapshot?.generated_at && <span className="machine-asof">{formatDateTime(snapshot.generated_at)} 更新</span>}
      <button type="button" className="btn btn-ghost icon-button" onClick={state.reload}
        disabled={state.refreshing} title="刷新" aria-label="刷新"><RefreshCw /></button>
    </>} />
    {state.loading && !snapshot && <Skeleton lines={5} />}
    {state.error && !snapshot ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
    {snapshot && summary && <div className="desk-col">
      {showStaleBanner && <Alert tone="warning" title={state.error ? '更新失败，显示上次获取的数据' : '部分数据已过期'} />}
      {(anyUnavailable || anyUnknown || gpuStatus === 'unknown' || gpuStatus === 'unavailable') &&
        <Alert tone="warning" title={partialTitle} />}
      <section className="panel desk-panel machine-summary">
        <header><h2>{copy.resources.computeSummary}</h2>
          {showAll && <Link to="/admin/gpu">GPU 用量</Link>}
          {ok.inventory && <span className="machine-count"><b>{summary.node_count} 个</b>计算节点 · {summary.ready_node_count} 个就绪</span>}
        </header>
        <div className="machine-totals">
          {metrics.map(({key,label,Icon,format}) => {
            const total = ok.inventory ? summary.allocatable[key] : null
            const spare = ok.allocations && ok.inventory ? summary.remaining?.[key] : null
            return <div key={key}>
              <span><Icon />{label} 余量</span>
              <div className="machine-number"><strong>{spare == null ? '未知' : format(spare)}</strong>{total != null && <small> / {format(total)}</small>}</div>
              <Bar max={total} value={spare} label={label + ' 余量'} />
            </div>
          })}
        </div>
        <div className="machine-info">
          {ok.inventory && gpuGroups.map(([name, count]) => <span key={name}>{name} × {count}</span>)}
          <details><summary>资源明细</summary>
            <div className="machine-more">
              <div><span>{copy.resources.gpuModelRegistered}</span>
                <b>{ok.inventory && summary.physical_gpu_count != null ? summary.physical_gpu_count + ' 张' : '未知'}</b>
                {ok.allocations && ok.inventory && summary.allocated && summary.remaining && <span>已分配 {summary.allocated.gpu_cards} · 按分配余量 {summary.remaining.gpu_cards}</span>}
              </div>
              <div><span>可接收工作区的节点</span><b>{ok.inventory ? summary.eligible_node_count ?? '未知' : '未知'}</b></div>
              <div><span>CPU 实测用量</span><b>{ok.metrics ? formatCpu(summary.usage?.cpu_millis) : '未知'}</b></div>
              <div><span>内存实测用量</span><b>{ok.metrics ? formatBytes(summary.usage?.memory_bytes) : '未知'}</b></div>
              <SourcesView sources={snapshot.sources} now={now} />
            </div>
          </details>
        </div>
      </section>
      <section className="machine-nodes">
        <header><h2>{group ? '计算节点' : '节点'} <small>{primary.length}</small></h2>
          <button type="button" className="btn btn-small btn-ghost" aria-expanded={filters} onClick={()=>setFilters(v=>!v)}>
            <SlidersHorizontal />{applied ? '已筛选' : '筛选'}</button></header>
        <div className="machine-filter" hidden={!filters}>
          <input type="search" value={query} onChange={event=>setQuery(event.target.value)} placeholder="搜索节点" aria-label="搜索节点名称" />
          <select value={role} onChange={event => setRole(event.target.value as RoleFilter)} aria-label={copy.resources.filterRole}>
            <option value="all">全部角色</option>
            {roles.map(item => <option key={item} value={item}>{roleZh(item)}</option>)}
          </select>
          <select value={model} onChange={event=>setModel(event.target.value)} aria-label={copy.resources.filterModel}>
            <option value="all">全部 GPU 型号</option>
            {models.map(item => <option key={item}>{item}</option>)}
          </select>
          <select value={allocation} onChange={event=>setAllocation(event.target.value as AllocationFilter)} aria-label={copy.resources.filterAllocation}>
            <option value="all">全部分配状态</option>
            <option value="allocated">已分配</option><option value="unallocated">未分配</option><option value="unknown">未知</option>
          </select>
          <button type="button" className="btn btn-ghost btn-small" onClick={()=>{setRole('all'); setModel('all'); setAllocation('all'); setQuery('')}}>重置</button>
        </div>
        {!nodes.length && <EmptyState title={copy.resources.emptyTitle} hint={copy.resources.emptyHint} />}
        {cards(primary)}
        {!!others.length && <details className="machine-others">
          <summary>其他节点（{others.length}）</summary>
          {cards(others)}
        </details>}
      </section>
    </div>}
  </div>
}

const metrics = [
  {key:'gpu_cards', label:'GPU', Icon:Gpu, format:(v:number)=> v + ' 张'},
  {key:'cpu_millis', label:'CPU', Icon:Cpu, format:formatCpu},
  {key:'memory_bytes', label:'内存', Icon:MemoryStick, format:formatBytes},
] as const

function SourcesView({sources,now}:{sources:Sources;now:number}) {
  return <div className="machine-sources">
    {(Object.keys(sources) as (keyof Sources)[]).map(key=>
      <SourceChip key={key} name={sourceNameZh(key)} source={sources[key]} now={now} />)}
  </div>
}

function Bar({max,value,label}:{max?:number|null;value?:number|null;label:string}) {
  if (max == null || max <= 0 || value == null || value < 0) return null
  return <progress max={max} value={Math.min(max,value)} aria-label={label}/>
}

function NodeCard({ node, now, open, onToggle }: { node: ResourceNode; now: number; open: boolean; onToggle: () => void }) {
  const inventory = effectiveStatus(node.sources.inventory, now)
  const allocations = effectiveStatus(node.sources.allocations, now)
  const telemetry = effectiveStatus(node.sources.gpu_telemetry, now)
  const measured = effectiveStatus(node.sources.metrics, now)
  const current = inventory === 'fresh'
  const assigned = allocations === 'fresh' ? node.allocated : undefined
  const usage = measured === 'fresh' ? node.usage : undefined
  const ready = current && node.ready && !node.cordoned
  const presence = gpuPresence(node, inventory, telemetry)
  const hasGpu = presence === 'present' || (presence === 'unknown' && (node.role === 'compute' || node.gpu_devices.length > 0))
  const status = !current ? statusLabel(inventory) : node.cordoned ? '暂停调度' : node.ready == null ? '未知' : node.ready ? '就绪' : '未就绪'
  const note = node.workspace_eligible === false ? copy.resources.notEligible : ''
  const details = (key: keyof ResourceVector) => {
    if (key !== 'gpu_cards') return usage?.[key] == null ? '待采集' :
      key === 'cpu_millis' ? formatCpu(usage[key]) : formatBytes(usage[key])
    if (telemetry !== 'fresh' || !node.gpu_devices_complete || !node.gpu_devices.length ||
      node.gpu_devices.some(device => device.utilization_percent == null)) return '待采集'
    return node.gpu_devices.map(device => device.utilization_percent + '%').join(' · ')
  }
  const values = telemetry === 'fresh' && node.gpu_devices_complete ? node.gpu_devices.map(d => d.details) : []
  const driver = values[0]
  const uniform = driver?.driver && values.every(d => d?.driver === driver.driver && d?.driver_cuda === driver.driver_cuda)
  const byResource = hasGpu ? metrics : metrics.slice(1)
  return <article className="node-card desk-panel machine" aria-label={node.name}>
    <header><h3>{node.name}</h3><span className={ready ? 'machine-ok' : 'machine-warn'}>{status}</span></header>
    <small>{[node.role === 'other' && note ? null : roleZh(node.role), current && note].filter(Boolean).join(' · ')}</small>
    {hasGpu && uniform && <div className="machine-driver">
      <span>驱动 {driver.driver}</span>
      {driver.driver_cuda && <span>支持至 CUDA {driver.driver_cuda}</span>}
      {driver.compute_capability && values.every(d => d?.compute_capability === driver.compute_capability) &&
        <span>算力 {driver.compute_capability}</span>}
    </div>}
    <div className="machine-grid">
      <div className="machine-line machine-labels"><span>资源</span><span>调度分配 / 上限</span><span>实测用量</span></div>
      {byResource.map(({key,label,format})=>{
        const value=assigned?.[key]
        const total=current ? node.allocatable[key] : null
        return <div className="machine-line" key={key}>
          <span>{label}</span>
          <div>
            {value == null ? <span>待采集</span> : <b>{format(value)}</b>}
            {total != null && <small> / {format(total)}</small>}
          </div>
          <div>{details(key)}</div>
        </div>
      })}
    </div>
    <div className="machine-footer">
      <details>
        <summary>节点详情</summary>
        <div className="machine-more">
          {current && byResource.map(({key,label,format})=>
            <div key={key}><span>{label} 总容量</span><b>{format(node.capacity[key])}</b>
              {allocations === 'fresh' && node.remaining && <span>余量 {format(node.remaining[key])}</span>}</div>)}
          <SourcesView sources={node.sources} now={now} />
        </div>
      </details>
      {hasGpu && <button className="btn btn-ghost btn-small" type="button" aria-expanded={open}
        aria-label={open ? '收起逐卡详情' : '展开逐卡详情'} onClick={onToggle}>逐卡详情<ChevronDown /></button>}
    </div>
    {open && hasGpu && <DeviceList node={node} known={current} allocation={allocations === 'fresh'} telemetry={telemetry} />}
  </article>
}

function DeviceList({node,known,allocation,telemetry}:{node:ResourceNode;known:boolean;allocation:boolean;telemetry:Effective}) {
  return <div className="machine-devices">
    <h4>GPU 逐卡 <small>GPU 资源池</small></h4>
    {telemetry !== 'fresh' && <p className="muted small">{gpuTelemetryText(telemetry)}</p>}
    {!node.gpu_devices_complete && <p className="muted small">{copy.resources.gpuDevicesIncomplete}</p>}
    {!node.gpu_devices.length && <span>{copy.resources.gpuUnknown}</span>}
    {node.gpu_devices.map(device=>{
      const allocated=allocation ? device.allocation : 'unknown'
      const details = telemetry === 'fresh' && known ? device.details : undefined
      return <div key={device.index} className="machine-device">
        <div className="machine-ident">
          <b>#{device.index}</b><strong>{known && device.model ? device.model : '未知'}</strong>
          <small>{gpuPermissionLabel(device.permission_label,known)}</small>
        </div>
        <div>
          <Pill tone={allocated === 'allocated' ? 'warning' : allocated === 'unallocated' ? 'success' : 'neutral'}>
            {allocated === 'allocated' ? '已分配' : allocated === 'unallocated' ? '未分配' : copy.resources.allocationUnconfirmed}</Pill>
          {allocated === 'allocated' && device.workspace_name && <small>工作区：{device.workspace_name}</small>}
        </div>
        <div className="machine-telemetry">
          <span>显存 {formatBytes(telemetry === 'fresh' ? device.memory_used_bytes : null)} / {formatBytes(known ? device.memory_total_bytes : null)}</span>
          <span>利用率 {telemetry === 'fresh' && device.utilization_percent != null ? device.utilization_percent + '%' : '未知'}</span>
        </div>
        {details && (details.temperature_c != null || details.power_w != null) && <div className="machine-telemetry">
          {details.temperature_c != null && <span>温度 {details.temperature_c} °C</span>}
          {details.power_w != null && <span>功耗 {Math.round(details.power_w)} W
            {details.power_limit_w != null && ' / ' + Math.round(details.power_limit_w) + ' W'}</span>}
        </div>}
        <Bar label={'GPU ' + device.index + ' 显存'} max={known ? device.memory_total_bytes : null}
          value={telemetry === 'fresh' ? device.memory_used_bytes : null} />
      </div>
    })}
  </div>
}
