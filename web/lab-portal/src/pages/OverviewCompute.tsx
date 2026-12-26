import { Link } from 'react-router-dom'
import { ChevronRight, Pencil, Plus } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useHasTaskDraft } from '../portal/TaskDraft'
import { useTrackJob } from '../portal/TrainingProgress'
import { useAsync } from '../hooks/useAsync'
import { useVisiblePoll } from '../hooks/useVisiblePoll'
import { r15Client } from '../api/r15-adapter'
import type { Me } from '../api/types'
import { isRunningJob, trainingStatus, type TrainingJob } from '../api/training'
import { ResultShortcut } from '../components/TrainingOutput'
import { grantTaskLink, newTrainingDraft, trainingCapacity, trainingApplication } from '../lib/trainingCapacity'
import { displayProject } from '../lib/trainingInput'
import { formatDateTime, formatDuration } from '../lib/format'

function RecentTask({ job }: { job: TrainingJob }) {
  return <div className="desk-current">
    <Link className="desk-row" to={'/training/' + job.id}>
      <span className="desk-row-text">
        <strong>{displayProject(job.spec)} / {job.spec.script}</strong>
        <small>{formatDateTime(job.created_at)}</small>
      </span>
      <span className={'desk-state is-' + job.status}>{trainingStatus[job.status]}</span>
      <ChevronRight className="desk-next" aria-hidden />
    </Link>
    <ResultShortcut job={job} />
  </div>
}

export function OverviewCompute({ me, awaitingApproval }: { me: Me; awaitingApproval: boolean }) {
  const { api } = usePortal()
  const { enabled, linear } = useTrainingAccess()
  const saved = useHasTaskDraft()
  const id = me.subject.coder_user_id
  const { usage, reserved } = me.usage
  const allowance = enabled ? me.training_allowance : undefined
  const cards = useAsync(() => r15Client(api).listGPUTypes(),
    [api, id, usage.gpu_standard, reserved.gpu_standard], id)
  // The GPU workspace endpoint cannot tell us the student's training limit.
  const shared = !allowance
  const quota = useAsync(() => shared && api.getGpuAuthorizations ? api.getGpuAuthorizations() : Promise.resolve(null),
    [api, id, shared, usage.gpu_standard, reserved.gpu_standard], id)
  const jobs = useAsync(() => enabled ? api.listTrainingJobs!({ limit: 1 }) : Promise.resolve(null),
    [api, enabled, id], id, { clearOnError: true })
  const recent = enabled && !jobs.error ? jobs.data?.items[0] : undefined
  const active = recent && isRunningJob(recent)
  useTrackJob(recent)
  useVisiblePoll(jobs.reload, enabled ? active ? 7000 : 30000 : 0, jobs.loading)
  useVisiblePoll(cards.reload, 30000, cards.loading)
  useVisiblePoll(quota.reload, shared ? 30000 : 0, quota.loading)

  const tier = cards.error ? undefined : cards.data?.tiers?.standard
  const total = tier?.total ?? -1
  const free = tier?.available ?? -1
  const known = tier?.capacity_known && Number.isInteger(total) && total > 0 && Number.isInteger(free) && free >= 0 && free <= total
  const open = me.pools.find(p => p.id === 'gpu-standard')?.open
  const mine = !quota.error ? quota.data?.pools?.['gpu-standard']?.remaining_cards : undefined
  const personal = typeof mine === 'number' && Number.isSafeInteger(mine) && mine >= 0
  const draft = newTrainingDraft(me)
  const capacity = trainingCapacity(me, draft)
  const request = capacity.needsGrant && !saved && !awaitingApproval
  const approved = enabled ? capacity.approval : undefined
  const limit = approved ? approved.spec.max_spec.gpu_standard : allowance?.standard_cards
  const seconds = approved ? approved.run_seconds : (allowance?.max_minutes ?? 0) * 60
  const trainingOnly = !!(allowance || approved)
  const canStart = open && enabled && !active && !jobs.error && !!jobs.data
  const start = approved && !saved ? grantTaskLink(approved) : { to: request ? trainingApplication() : '/training/new' }

  return <section className="desk-panel desk-compute">
    <header><h2>{enabled ? 'GPU 任务' : '集群 GPU'}</h2>
      {enabled ? <Link to="/training">全部任务<ChevronRight /></Link> : <Link to="/resources">集群资源<ChevronRight /></Link>}
    </header>
    <div className="desk-capacity">
      <div className="desk-availability">
        <Link to={approved || !trainingOnly ? '/grants' : '/training'}>
          <span>{approved ? '已批训练' : allowance ? '单次训练' : enabled ? '共用额度剩余' : '工作区可用'}</span>
          <div className="desk-figure">{!open ? '未开放' : trainingOnly ?
            limit ? <><strong>{limit}</strong> 张{seconds ? ' · ' + formatDuration(seconds) : ''}</> : '按次申请'
            : personal ? <><strong>{mine}</strong> 张</> : '待确认'}</div>
        </Link>
        <Link to="/resources">
          <span>集群空闲</span>
          <div className="desk-figure">{open ? known ? <><strong>{free}</strong> / {total} 张</> : '暂未获取' : '未开放'}</div>
        </Link>
      </div>
      {canStart && <Link className="btn btn-secondary" {...start}>
        {saved ? <><Pencil />继续填写</> : <><Plus />{request ? '申请 GPU' : awaitingApproval && capacity.needsGrant ? '准备任务' : '新建任务'}</>}
      </Link>}
    </div>
    {jobs.error && enabled ? <div className="desk-empty" role="status">任务状态暂不可用
      <button className="btn btn-small btn-secondary" onClick={jobs.reload}>重试</button>
    </div> : recent ? <RecentTask job={recent} /> : canStart && linear && !capacity.needsGrant && !capacity.lowQuota && !approved && !saved ?
      <Link className="desk-sample" to="/training/new?example=linear">试用训练示例<ChevronRight aria-hidden /></Link> : null}
  </section>
}
