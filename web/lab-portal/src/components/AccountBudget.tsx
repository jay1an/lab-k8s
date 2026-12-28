import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Me, UsageView } from '../api/types'
import { copy } from '../i18n/zh'
import { formatResourceBytes } from '../lib/format'
import { poolAccess } from '../lib/pool_access'
import { Alert } from './ui'

const cards = (value: number) => value + ' 张'
const resources = [
  { key: 'cpu_millicores', label: copy.quota.cpu, format: (n: number) => n / 1000 + ' 核' },
  { key: 'memory_bytes', label: copy.quota.memory, format: (n: number) => (n === 0 ? '0 GiB' : formatResourceBytes(n)) },
  { key: 'gpu_standard', label: copy.quota.gpuStandard, format: cards },
  { key: 'gpu_premium', label: copy.quota.gpuPremium, format: cards },
  { key: 'workspaces', label: '运行中的工作区', format: (n: number) => n + ' 个' },
] as const

function workspaceStatus(me: Me, waiting: boolean) {
  if (!me.pools.some((p) => p.id === 'gpu-standard' && p.open)) return copy.quota.notOpen
  switch (poolAccess(me, 'gpu-standard').kind) {
    case 'bound':
      return '仅限原工作区'
    case 'grant':
      return '已授权'
    case 'planned':
      return '待生效'
    default:
      return waiting ? '审批中' : '需申请'
  }
}

interface MeterProps {
  resource: (typeof resources)[number]
  view: UsageView
  gpuStatus: string
}

function BudgetMeter({ resource: { key, label, format }, view, gpuStatus }: MeterProps) {
  const limit = view.limits[key === 'workspaces' ? 'max_workspaces' : key]
  const used = view.usage[key]
  const reserved = view.reserved[key]
  const remaining = view.effective[key]
  const unmeasured = view.usage_source === 'unknown' || used == null || reserved == null || remaining == null
  if (limit == null || unmeasured) {
    return (
      <div className="desk-meter">
        <dt>{label}</dt>
        <dd>{limit == null ? copy.common.notConfigured : copy.common.unknown}</dd>
      </div>
    )
  }

  const occupied = used + reserved
  const zeroBaseGPU = key === 'gpu_standard' && limit === 0 && occupied === 0
  const usedShare = limit > 0 ? Math.min(1, used / limit) : 0
  const reservedShare = limit > 0 ? Math.min(1 - usedShare, reserved / limit) : 0
  const details = [
    label,
    '已用 ' + format(used),
    '预留 ' + format(reserved),
    '剩余 ' + format(Math.max(0, remaining)),
  ].join('，')
  return (
    <div className="desk-meter">
      <dt>{zeroBaseGPU ? 'GPU 工作区' : label}</dt>
      <dd>
        {limit > 0 ? (
          <>
            <strong>{format(occupied)}</strong> / {format(limit)}
          </>
        ) : occupied > 0 ? (
          <strong>占用 {format(occupied)}</strong>
        ) : zeroBaseGPU ? (
          gpuStatus
        ) : (
          copy.quota.notOpen
        )}
      </dd>
      {limit > 0 && (
        <dd className="desk-progress">
          <span className="desk-track" role="img" aria-label={details} title={details}>
            <span style={{ width: usedShare * 100 + '%' }} />
            <span style={{ width: reservedShare * 100 + '%' }} />
          </span>
        </dd>
      )}
      {reserved > 0 && <dd className="desk-reserved">含预留 {format(reserved)}</dd>}
    </div>
  )
}

interface Props {
  me: Me
  waiting: boolean
  releasing: boolean
}

export function AccountBudget({ me, waiting, releasing }: Props) {
  const view = me.usage
  const premium =
    me.pools.some((p) => p.id === 'gpu-premium' && p.open) ||
    !!view.usage.gpu_premium ||
    !!view.reserved.gpu_premium
  const gpuStatus = workspaceStatus(me, waiting)
  return (
    <section className="desk-panel desk-budget" aria-labelledby="account-budget-title">
      <header>
        <h2 id="account-budget-title">额度</h2>
        <Link to="/requests/new?pool=gpu-standard">
          申请资源
          <ChevronRight aria-hidden />
        </Link>
      </header>
      {view.over_budget && (
        <Alert tone="danger" title={copy.quota.overTitle}>
          请先释放部分资源。
        </Alert>
      )}
      {view.usage_source !== 'ledger' && (
        <p className="desk-warn">{view.usage_source === 'mixed' ? '部分用量仍在更新' : '用量暂不可用'}</p>
      )}
      <dl>
        {resources
          .filter((row) => row.key !== 'gpu_premium' || premium)
          .map((row) => (
            <BudgetMeter key={row.key} resource={row} view={view} gpuStatus={gpuStatus} />
          ))}
      </dl>
      <p className="desk-note" role="status">
        {releasing ? '正在核对额度…' : '已占用 / 个人上限'}
      </p>
    </section>
  )
}
