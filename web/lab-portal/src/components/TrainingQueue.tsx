import { Clock3 } from 'lucide-react'
import { trainingReason, type TrainingJob } from '../api/training'
import { formatDateTime } from '../lib/format'
import { elapsed } from './TrainingStatus'

// Only describe the most recent, complete placement returned by Policy.
// Local totals cannot tell us whether a whole job can start on the same hosts.
function shortfall(job: TrainingJob) {
  const gap = job.queue_shortfall
  const { gpu_count = 1, node_count = 1, cpu, memory_gib } = job.spec
  if (!gap || !job.reason?.startsWith('waiting_for_') || job.reason === 'waiting_for_inventory') return ''
  const needs = [[gap.cards, gpu_count], [gap.cpu, cpu], [gap.memory_gib, memory_gib]]
  if (needs.some(([n, limit]) => !Number.isInteger(n) || n < 0 || n > limit)) return ''
  const missing: string[] = []
  if (gap.cards) missing.push(gap.cards + ' 张显卡')
  if (gap.cpu) missing.push(gap.cpu + ' 核 CPU')
  if (gap.memory_gib) missing.push(gap.memory_gib + ' GiB 内存')
  if (!missing.length) return ''
  const shape = node_count === 2
    ? '两台机器各需 ' + gpu_count / 2 + ' 张卡'
    : gpu_count > 1 ? '需要同机 ' + gpu_count + ' 张卡' : ''
  return (shape ? shape + '，' : '') + '还缺 ' + missing.join('、') + '。'
}

export function TrainingQueue({ job, stale }: { job: TrainingJob; stale: boolean }) {
  if (job.status !== 'queued') return null
  const reason = stale || job.reason === 'waiting_for_quota' ? '' : shortfall(job) || trainingReason(job)
  const expires = job.queue_expires_at
  const approval = job.approval_expires_at
  if (!reason && !job.queued_at && !expires && !approval) return null
  return (
    <section className="task-queue" aria-label="排队信息">
      {reason && <p role="status">{reason}</p>}
      <dl>
        {job.queued_at && (
          <div>
            <dt><Clock3 size={15} aria-hidden="true" />已排队</dt>
            <dd>{elapsed(job.queued_at)}</dd>
          </div>
        )}
        {approval && (
          <div>
            <dt>单次授权到期</dt>
            <dd><time dateTime={approval}>{formatDateTime(approval)}</time></dd>
          </div>
        )}
        {expires && (
          <div>
            <dt>排队截止</dt>
            <dd><time dateTime={expires}>{formatDateTime(expires)}</time></dd>
          </div>
        )}
      </dl>
    </section>
  )
}
