import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ListChecks, SquareTerminal } from 'lucide-react'
import type { Me } from '../api/types'
import type { TrainingTier } from '../api/training'
import { usePortal } from '../portal/PortalProvider'
import { ApplicationDrafts } from '../portal/ApplicationDrafts'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { poolFor } from '../lib/trainingCapacity'
import { cardChoices, cardLimit, pairMinimum } from '../lib/trainingOffer'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { Alert, EmptyState, ErrorState, Field, PageHeader, Skeleton } from '../components/ui'
import { Application } from '../components/ResourceApplication'
import { formatCpu, formatResourceBytes } from '../lib/format'
import { cpuCreationBlocker } from '../lib/pool_access'
import { requestPools as names } from '../lib/workspace_catalog'
import { copy } from '../i18n/zh'
import './overview.css'
import './setup.css'
import './application.css'

const pools = ['gpu-standard', 'gpu-premium', 'cpu'] as const
const tiers = ['standard', 'premium'] as const

export function NewRequestPage() {
  const { me } = usePortal()
  const training = useTrainingAccess()
  const workspace = useWorkspaceReturn()
  const [params, setParams] = useSearchParams()
  if (!me) return null

  const open = (id: string) => me.pools.some((item) => item.id === id && item.open)
  const choices =
    training.enabled && open('cpu')
      ? tiers.filter((tier) => open(poolFor(tier)) && cardLimit(training.profiles, tier) > 0)
      : []
  const pool = params.get('pool')
  const task = params.get('for') === 'training'
  const fixed = task && ['minutes', 'hours', 'cards'].some((key) => params.has(key))
  const preferred = choices.find((tier) => poolFor(tier) === pool) ?? choices[0]

  // Only the generic entry offers both uses. A request from a workspace or
  // a particular run must never change into a different kind of approval.
  const mode = !workspace && !fixed && preferred && (
    <div role="group" aria-label="资源用途" className="setup-kind">
      <button
        type="button"
        aria-pressed={!task}
        onClick={() => {
          if (task) setParams({ pool: poolFor(preferred) }, { replace: true })
        }}
      >
        <SquareTerminal />
        <span>
          工作区<small>交互调试</small>
        </span>
      </button>
      <button
        type="button"
        aria-pressed={task}
        onClick={() => {
          if (!task) setParams({ pool: poolFor(preferred), for: 'training' }, { replace: true })
        }}
      >
        <ListChecks />
        <span>
          GPU 任务<small>单次训练</small>
        </span>
      </button>
    </div>
  )

  return (
    <div className="setup application">
      {workspace && !task ? (
        <Link className="setup-back" {...workspace.link}>
          <ChevronLeft />
          返回创建工作区
        </Link>
      ) : (
        <Link className="setup-back" to="/requests">
          <ChevronLeft />
          我的申请
        </Link>
      )}
      <PageHeader title={task ? '申请 GPU 任务额度' : copy.requestForm.title} />
      <ApplicationDrafts key={me.subject.coder_user_id}>
        {task ? (
          <TrainingApplication me={me} choices={choices} mode={mode} fixed={fixed} />
        ) : (
          <WorkspaceRequest me={me} mode={mode} />
        )}
      </ApplicationDrafts>
    </div>
  )
}

function TrainingApplication({
  me,
  choices,
  mode,
  fixed,
}: {
  me: Me
  choices: TrainingTier[]
  mode: React.ReactNode
  fixed: boolean
}) {
  useVisibleMeRefresh(30_000)
  const training = useTrainingAccess()
  const [params, setParams] = useSearchParams()
  if (training.pending) return <Skeleton />
  if (training.error) return <ErrorState error={training.error} onRetry={training.retry} />
  if (!training.enabled)
    return <EmptyState title="当前账号未开通 GPU 任务" action={<Link to="/requests">我的申请</Link>} />
  const tier = tiers.find((item) => poolFor(item) === params.get('pool'))
  const cards = Number(params.get('cards') ?? '1')
  const counts = tier ? cardChoices(training.profiles, tier, me) : []
  if (tier && !counts.includes(cards) && cardChoices(training.profiles, tier).includes(cards))
    return <EmptyState title={pairMinimum} action={<Link to="/training/new">重新选卡</Link>} />
  const limit = Math.max(0, ...counts)
  if (
    !tier ||
    params.getAll('pool').length !== 1 ||
    params.getAll('cards').length > 1 ||
    !Number.isInteger(cards) ||
    cards < 1 ||
    !counts.includes(cards)
  )
    return <EmptyState title="当前没有匹配的训练配置" action={<Link to="/training/new">重新选卡</Link>} />
  if (!choices.includes(tier))
    return <EmptyState title="训练资源暂未开放" action={<Link to="/training">GPU 任务</Link>} />

  const suggested = Number(params.get('minutes') ?? Number(params.get('hours')) * 60)
  const minutes = Number.isInteger(suggested) && suggested >= 1 && suggested <= 1440 ? suggested : 60
  const selector = !fixed && choices.length > 1 && (
    <Field label="训练资源池">
      <select
        value={poolFor(tier)}
        onChange={(event) => setParams({ pool: event.target.value, for: 'training' }, { replace: true })}
      >
        {choices.map((item) => (
          <option key={item} value={poolFor(item)}>
            {names[poolFor(item)]}
          </option>
        ))}
      </select>
    </Field>
  )
  return (
    <Application
      key={[me.subject.coder_user_id, tier, cards, minutes, fixed].join('/')}
      me={me}
      pool={poolFor(tier)}
      maxHours={24}
      mode={mode}
      selector={selector}
      taskConfig={{ tier, cards, minutes, limit, fixed, counts }}
    />
  )
}

function WorkspaceRequest({ me, mode }: { me: Me; mode: React.ReactNode }) {
  const [params, setParams] = useSearchParams()
  const available = pools.filter((value) => me.pools.some((item) => item.id === value))
  const pick =
    available.find((value) => value === params.get('pool')) ??
    available.find((value) => me.pools.some((item) => item.id === value && item.open)) ??
    available[0]
  const pool = me.pools.find((item) => item.id === pick)
  const maxHours = pool?.max_lease_seconds ? Math.min(720, Math.floor(pool.max_lease_seconds / 3600)) : 720
  const cpu = me.pools.find((item) => item.id === 'cpu')
  const cpuDirect = cpu?.open
  const blocker = cpuDirect ? cpuCreationBlocker(me, cpu) : null
  const selector = available.length > 1 && (
    <Field label="工作区类型">
      <select
        aria-label="工作区类型"
        value={pick}
        onChange={(event) => setParams({ pool: event.target.value }, { replace: true })}
      >
        {available.map((value) => {
          const target = me.pools.find((item) => item.id === value)
          return (
            <option key={value} value={value} disabled={!target?.open || (value === 'cpu' && !!blocker)}>
              {names[value]}
              {!target?.open ? '（未开放）' : ''}
            </option>
          )
        })}
      </select>
    </Field>
  )
  if (!pool?.open)
    return (
      <section className="desk-panel setup-form">
        {mode}
        {selector}
        <Alert tone="warning" title="该资源池未开放">
          {pool?.closed_reason || '当前没有可申请的资源。'}
        </Alert>
      </section>
    )
  if (pick === 'cpu' && cpuDirect)
    return (
      <section className="desk-panel setup-form">
        {mode}
        {selector}
        {blocker ? (
          <>
            <Alert tone="warning" title="暂时无法创建 CPU 工作区">
              {blocker}
            </Alert>
            <div>
              <Link className="btn btn-secondary" to="/storage">
                查看个人磁盘
              </Link>
            </div>
          </>
        ) : (
          <CpuAccess me={me} />
        )}
      </section>
    )
  return (
    <Application
      key={me.subject.coder_user_id + '/' + pick}
      me={me}
      pool={pick}
      maxHours={maxHours}
      mode={mode}
      selector={selector}
    />
  )
}

function CpuAccess({ me }: { me: Me }) {
  const { limits, usage, reserved, effective } = me.usage
  const occupied = (a?: number | null, b?: number | null) => (a == null || b == null ? null : a + b)
  return (
    <>
      <header>
        <h2>CPU 池无需审批</h2>
      </header>
      <table className="allocation-table">
        <caption>账号资源占用</caption>
        <thead>
          <tr>
            <th>资源</th>
            <th>总额</th>
            <th>已占</th>
            <th>可用</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>CPU</th>
            <td>{formatCpu(limits?.cpu_millicores)}</td>
            <td>{formatCpu(occupied(usage?.cpu_millicores, reserved?.cpu_millicores))}</td>
            <td>{formatCpu(effective?.cpu_millicores)}</td>
          </tr>
          <tr>
            <th>内存</th>
            <td>{formatResourceBytes(limits?.memory_bytes)}</td>
            <td>{formatResourceBytes(occupied(usage?.memory_bytes, reserved?.memory_bytes))}</td>
            <td>{formatResourceBytes(effective?.memory_bytes)}</td>
          </tr>
        </tbody>
      </table>
      <span className="muted small">停止空闲工作区可释放占用。单个工作区超出总额时，请联系管理员提额。</span>
      <div className="application-actions">
        <Link to="/workspaces" className="btn btn-secondary">
          前往工作区
        </Link>
        <Link to="/workspaces/new?pool=cpu" className="btn btn-primary">
          创建工作区
        </Link>
      </div>
    </>
  )
}
