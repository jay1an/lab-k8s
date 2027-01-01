import { useEffect, useMemo, useState } from 'react'
import { isRunningJob, type TrainingJob } from '../api/training'
import { displayProject, showCommand, showScript } from '../lib/trainingInput'
import { jobGPU, launchMethod } from '../lib/trainingHardware'
import { historyPageSize, useTrainingHistory } from './useTrainingHistory'

export const taskFilters = [
  ['all', '全部'],
  ['active', '进行中'],
  ['succeeded', '已完成'],
  ['failed', '失败或超时'],
  ['cancelled', '已取消'],
] as const
type Filter = (typeof taskFilters)[number][0]

export type TaskMatch = { job: TrainingJob; project: string; command: string; hardware: string }

// Display the text that actually matched. The short command omits the
// launcher, and the node normally appears only on the detail screen.
export function matchTask(job: TrainingJob, filter: Filter, query: string): TaskMatch | null {
  if (filter === 'active' && !isRunningJob(job)) return null
  if (filter === 'failed' && job.status !== 'failed' && job.status !== 'timed_out') return null
  if ((filter === 'cancelled' || filter === 'succeeded') && job.status !== filter) return null
  const project = displayProject(job.spec)
  const command = showScript(job.spec)
  const hardware = jobGPU(job) + (job.spec.launcher === 'torchrun' ? ' · ' + launchMethod(job.spec) : '')
  const includes = (value: string) => value.toLocaleLowerCase().includes(query)
  const row = { job, project, command, hardware }
  if (!query || [project, command, hardware].some(includes)) return row
  const full = showCommand(job.spec)
  if (includes(full)) return { ...row, command: full }
  const node = job.placement?.node
  if (node && includes(node)) return { ...row, command: node + ' · ' + command }
  return null
}

// Each search can fetch at most 100 older jobs before asking to continue.
// Only cursors go to the API. Keep project paths and arguments out of URLs,
// history entries and browser storage, including when returning from a detail.
const pageBudget = 5

function searchSummary(scanned: number, hits: number, shown: number, complete: boolean) {
  if (!complete) return '已查 ' + scanned + ' 条，显示 ' + shown + ' 条'
  return '匹配 ' + hits + ' 条' + (hits > shown ? '，显示 ' + shown + ' 条' : '')
}

export function useTaskSearch(enabled: boolean) {
  const list = useTrainingHistory(enabled)
  const { data, loading, error, loadMore } = list
  const [filter, setStatus] = useState<Filter>('all')
  const [search, setText] = useState('')
  const [limit, setLimit] = useState(historyPageSize)
  const [through, setThrough] = useState(0)
  const query = search.trim().toLocaleLowerCase()
  const filtering = filter !== 'all' || !!query
  const hits = useMemo(
    () => (data?.items ?? []).map((job) => matchTask(job, filter, query)).filter((row) => row !== null),
    [data, filter, query],
  )
  const page = data?.cursors.length ?? 0
  const pending = filtering && !!data?.next_cursor && hits.length < limit && page < through

  useEffect(() => {
    if (!enabled || !pending || loading || error) return
    const timer = window.setTimeout(loadMore, 200)
    return () => window.clearTimeout(timer)
  }, [enabled, pending, error, loading, filter, query, loadMore])

  function change(status: Filter, text: string) {
    setStatus(status)
    setText(text)
    setLimit(historyPageSize)
    setThrough(page + pageBudget)
  }
  function more() {
    if (!filtering && hits.length <= limit) loadMore()
    if (hits.length >= limit) setLimit(limit + historyPageSize)
    setThrough(page + pageBudget)
  }
  const complete = !!data && !data.next_cursor && !error
  const visible = hits.slice(0, limit)
  const showMore = hits.length > limit || !!data?.next_cursor
  let summary = ''
  if (pending && !error) summary = '正在查找更早的任务…'
  else if (filtering && data && (visible.length || showMore)) {
    summary = searchSummary(data.items.length, hits.length, visible.length, complete)
  } else if (showMore) summary = '已加载 ' + visible.length + ' 条'

  return {
    list,
    filter,
    search,
    query,
    complete,
    summary,
    visible,
    canLoad: showMore && !pending && !error,
    loadLabel: list.more ? '加载中…' : filtering ? '继续查找' : '加载更早的任务',
    more,
    clear: () => change('all', ''),
    setFilter: (key: string) => change(taskFilters.find(([value]) => value === key)?.[0] ?? 'all', search),
    setSearch: (value: string) => change(filter, value),
  }
}
