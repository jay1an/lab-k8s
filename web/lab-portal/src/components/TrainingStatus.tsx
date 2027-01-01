import { isRunningJob, trainingStatus } from '../api/training'
import type { TrainingJob } from '../api/training'
import { Pill } from './ui'

function statusTone(job: TrainingJob) {
  if (job.status === 'failed' || job.status === 'timed_out') return 'danger'
  if (job.status === 'succeeded') return 'success'
  return isRunningJob(job) ? 'info' : 'neutral'
}

export function TrainingStatus({ job }: { job: TrainingJob }) {
  return <Pill tone={statusTone(job)}>{trainingStatus[job.status] || '待确认'}</Pill>
}

export function elapsed(since: string, until?: string) {
  const seconds = Math.max(0, Math.floor(((until ? Date.parse(until) : Date.now()) - Date.parse(since)) / 1000))
  if (!Number.isFinite(seconds)) return '—'
  if (seconds < 60) return seconds + ' 秒'
  if (seconds >= 3600) return Math.floor(seconds / 3600) + ' 小时 ' + Math.floor((seconds % 3600) / 60) + ' 分'
  return Math.floor(seconds / 60) + ' 分 ' + (seconds % 60) + ' 秒'
}

export function duration(job: TrainingJob): string {
  if (!job.started_at || (!job.finished_at && !isRunningJob(job))) return '—'
  return elapsed(job.started_at, job.finished_at)
}
