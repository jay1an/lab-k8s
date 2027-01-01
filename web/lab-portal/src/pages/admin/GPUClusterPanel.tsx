import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import type { GPUActivity, GPUWait, LiveDevice } from '../../api/credits'
import { Alert } from '../../components/ui'
import { clusterReading, deviceMemory, type NodeReading } from '../../lib/adminGPU'
import { formatDuration, formatTime } from '../../lib/format'

const queueReason: Record<GPUWait['reason'], string> = {
  waiting_for_gpu: '等待空闲显卡',
  waiting_for_pair: '等待双机资源',
  waiting_for_node: '等待同机资源',
  waiting_for_quota: '等待个人额度',
  waiting_for_inventory: '等待设备信息',
  waiting_for_node_cpu: '等待 CPU',
  waiting_for_node_memory: '等待内存',
  waiting_for_node_resources: '等待节点资源',
  scheduling: '等待调度',
}

function Waiting({ rows, asOf }: { rows: GPUWait[]; asOf: string }) {
  return (
    <details className="gpu-waiting">
      <summary>查看排队的 {rows.length} 项训练</summary>
      <ul>
        {rows.map((row, index) => {
          const wait = row.queued_at && Math.floor((Date.parse(asOf) - Date.parse(row.queued_at)) / 1000)
          return (
            <li key={row.username + '-' + index}>
              <b>
                {row.display_name || row.username} {row.display_name && <small>@{row.username}</small>}
              </b>
              <span>
                {row.cards} 张 ·{' '}
                {Object.hasOwn(queueReason, row.reason) ? queueReason[row.reason] : '等待调度'}
              </span>
              <span>
                {typeof wait === 'number' && wait >= 0 ? '已等 ' + formatDuration(wait) : '等待时长未知'}
              </span>
            </li>
          )
        })}
      </ul>
    </details>
  )
}

const stateLabels = { ready: '就绪', paused: '暂停调度', unready: '未就绪', unknown: '状态未知' }

function Occupant({ device: d, node }: { device: LiveDevice; node: NodeReading }) {
  if (!node.assigned) return <span className="gpu-uncertain">分配待确认</span>
  if (d.allocation === 'unallocated')
    return (
      <span className="gpu-free">
        {node.state === 'ready' && node.devices.length === node.allocatable ? '空闲' : '未分配'}
      </span>
    )
  if (!d.occupant) return <span>已分配</span>
  const owner = d.occupant
  return (
    <span className="gpu-occupant">
      <b>{owner.display_name || owner.username}</b>
      <small>
        {owner.display_name && '@' + owner.username + ' · '}
        {owner.source === 'training' ? '训练' : '工作区'}
      </small>
    </span>
  )
}

const percentage = (n: number | null) => (n == null ? '—' : Number(n.toFixed(1)) + '%')

function Machine({ node }: { node: NodeReading }) {
  const models = [...new Set(node.devices.map((d) => d.model).filter(Boolean))]
  return (
    <section className="gpu-machine" aria-label={node.name}>
      <div className="gpu-machine-head">
        <h3>
          {node.name} {models.length === 1 && <small>{models[0]}</small>}
        </h3>
        <span>
          {node.state !== 'ready' && <b>{stateLabels[node.state]} · </b>}
          {node.allocated === null ? '分配未知' : '已分配 ' + node.allocated + ' / ' + node.allocatable}
        </span>
      </div>
      {node.devices.length > 0 && (
        <ul>
          {node.devices.map((d) => (
            <li className="gpu-device" key={d.index}>
              <div className="gpu-device-name">
                <span className="gpu-index">
                  {models.length > 1 && d.model && d.model + ' '}#{d.index}
                </span>
                <Occupant node={node} device={d} />
              </div>
              <div className="gpu-util" aria-label="计算利用率">
                <small>利用率</small>
                <span className="gpu-track" aria-hidden>
                  {d.utilization_percent !== null && <i style={{ width: d.utilization_percent + '%' }} />}
                </span>
                <b>{percentage(d.utilization_percent)}</b>
              </div>
              <span className="gpu-memory">
                <small>显存</small>
                {deviceMemory(d.memory_used_bytes, d.memory_total_bytes)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {!node.complete ? (
        <p>逐卡数据{node.sample_at ? '不完整' : '暂不可用'}</p>
      ) : (
        <small className="gpu-sampled">{node.sample_at && formatTime(node.sample_at) + ' 采样'}</small>
      )}
    </section>
  )
}

export function GPUClusterPanel({ activity }: { activity: GPUActivity }) {
  // Expire stale assignments even without a new response, e.g. a suspended
  // browser tab. One clock for all machines, never a timer per device.
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const tick = () => {
      if (document.visibilityState !== 'hidden') setNow(Date.now())
    }
    const timer = window.setInterval(tick, 5000)
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [])
  const asOf = Date.parse(activity.as_of)
  const observed = Math.max(now, Date.now(), asOf)
  const expired = observed - asOf >= 90_000
  const cluster = !expired ? clusterReading(activity, observed) : null
  const { queue } = activity
  return (
    <section className="desk-panel gpu-live" aria-labelledby="gpu-live-title">
      <header>
        <h2 id="gpu-live-title">集群实况</h2>
        <Link to="/resources">
          集群资源
          <ChevronRight aria-hidden />
        </Link>
      </header>
      <dl className="gpu-stats">
        <div>
          <dt>已分配显卡</dt>
          <dd>
            {cluster?.allocated ?? '—'}
            {cluster && <small> / {cluster.capacity} 张</small>}
          </dd>
        </div>
        <div>
          <dt>平均利用率</dt>
          <dd>{percentage(cluster?.utilization ?? null)}</dd>
        </div>
        <div>
          <dt>显存占用</dt>
          <dd>{cluster?.memory ?? '—'}</dd>
        </div>
        <div>
          <dt>排队训练</dt>
          <dd>
            {expired ? '—' : queue.length}
            <small> 项</small>
          </dd>
        </div>
      </dl>
      {!expired && queue.length > 0 && <Waiting rows={queue} asOf={activity.as_of} />}
      {!cluster ? (
        <Alert tone="warning" title={expired ? '读数已过期，请刷新' : '集群读数暂不可用'} />
      ) : cluster.nodes.length === 0 ? (
        <p className="muted">未发现计算节点</p>
      ) : (
        <div className="gpu-machines">
          {cluster.nodes.map((n) => (
            <Machine key={n.name} node={n} />
          ))}
        </div>
      )}
    </section>
  )
}
