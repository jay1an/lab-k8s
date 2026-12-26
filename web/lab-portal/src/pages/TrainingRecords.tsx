import { useEffect, useRef } from 'react'
import { Pencil, Plus, RefreshCw, Search, X } from 'lucide-react'
import { taskFilters, useTaskSearch } from '../hooks/useTaskSearch'
import { Link } from 'react-router-dom'
import { isRunningJob } from '../api/training'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useHasTaskDraft } from '../portal/TaskDraft'
import { usePortal } from '../portal/PortalProvider'
import { exampleDraft } from '../lib/trainingInput'
import { useTrackJob } from '../portal/TrainingProgress'
import { trainingCapacity } from '../lib/trainingCapacity'
import { EmptyState, ErrorState, PageHeader, Skeleton } from '../components/ui'
import { TrainingRow } from './TrainingRow'
import { TrainingDetail } from './TrainingDetail'

// Only keep a DOM id and screen coordinate while this list is mounted.
// Neither search text nor project arguments belong in browser history.
function useTaskPosition(detailId?: string) {
  const selected = useRef<{ id: string; top: number } | null>(null)
  useEffect(() => {
    const previous = selected.current
    if (detailId || !previous) return
    selected.current = null
    const row = document.getElementById(previous.id)
    if (!row) return
    row.focus({ preventScroll: true })
    const scroll = document.scrollingElement
    if (scroll) {
      const top = Math.max(0, Math.min(previous.top, window.innerHeight - row.offsetHeight))
      scroll.scrollTop += row.getBoundingClientRect().top - top
    }
  }, [detailId])
  return (row: HTMLAnchorElement) => {
    selected.current = { id: row.id, top: row.getBoundingClientRect().top }
  }
}

export function TrainingRecords({
  detailId,
  onMissing,
}: {
  detailId?: string
  onMissing: (id: string) => void
}) {
  const results = useTaskSearch(!detailId)
  const { list } = results
  const jobs = list.data?.items ?? []
  const active = jobs.find(isRunningJob)
  useTrackJob(detailId ? null : (active ?? jobs[0]), list.error)
  const remember = useTaskPosition(detailId)
  if (detailId) return <TrainingDetail id={detailId} key={detailId} onMissing={onMissing} />
  return (
    <div className="tasks">
      <PageHeader
        title="GPU 任务"
        actions={
          <>
            {jobs.length > 0 && (
              <button
                type="button"
                className="btn btn-ghost icon-button"
                title="刷新"
                aria-label="刷新"
                onClick={list.reload}
                disabled={list.loading}
              >
                <RefreshCw />
              </button>
            )}
            {active ? (
              <Link className="btn btn-secondary" to={'/training/' + active.id}>
                查看当前任务
              </Link>
            ) : jobs.length ? (
              <CreateButton />
            ) : null}
          </>
        }
      />
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {!list.data && list.loading ? <Skeleton /> : null}
      {jobs.length ? (
        <RecentTasks results={results} remember={remember} />
      ) : !list.error && list.data ? (
        <TrainingWelcome />
      ) : null}
    </div>
  )
}

function CreateButton() {
  const saved = useHasTaskDraft()
  return (
    <Link className="btn btn-primary" to="/training/new">
      {saved ? (
        <>
          <Pencil />
          继续填写
        </>
      ) : (
        <>
          <Plus />
          新建任务
        </>
      )}
    </Link>
  )
}

function TrainingWelcome() {
  const { linear } = useTrainingAccess()
  const { me } = usePortal()
  const sample = me && trainingCapacity(me, exampleDraft(1))
  const showSample = !linear || (sample && !sample.needsGrant && !sample.approval && !sample.lowQuota)
  const saved = useHasTaskDraft()
  return (
    <section className="task-sheet task-welcome">
      <svg
        width="54"
        height="54"
        viewBox="0 0 48 48"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        aria-hidden="true"
      >
        <rect x="9" y="9" width="30" height="30" rx="7" />
        <path d="M16 9V5M24 9V5M32 9V5M16 39v4M24 39v4M32 39v4M5 16h4M5 24h4M5 32h4m30-16h4m-4 8h4m-4 8h4" />
        <path d="m21 18 9 6-9 6z" fill="currentColor" strokeLinejoin="round" />
      </svg>
      <h2>{saved ? '有一个任务尚未提交' : '还没有 GPU 任务'}</h2>
      {!saved && <p>提交 Python 脚本，训练结束自动释放显卡。</p>}
      <CreateButton />
      {!saved && showSample && (
        <Link to={linear ? '/training/new?example=linear' : '/guide?topic=training'}>用示例跑第一次训练</Link>
      )}
    </section>
  )
}

type Results = ReturnType<typeof useTaskSearch>
function HistoryToolbar({ results }: { results: Results }) {
  const { filter, search, setFilter, setSearch } = results
  return (
    <div className="task-toolbar">
      <div className="task-filters" role="group" aria-label="任务状态">
        {taskFilters.map(([value, label]) => (
          <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>
            {label}
          </button>
        ))}
      </div>
      <select
        className="task-select"
        value={filter}
        aria-label="任务状态"
        onChange={(e) => setFilter(e.target.value)}
      >
        {taskFilters.map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
      <div className="ws-search">
        <Search aria-hidden="true" />
        <input
          type="search"
          autoComplete="off"
          value={search}
          placeholder="项目、脚本或参数"
          aria-label="搜索任务"
          onChange={(e) => setSearch(e.target.value)}
        />
        {search && (
          <button type="button" aria-label="清空搜索" className="icon-button" onClick={() => setSearch('')}>
            <X />
          </button>
        )}
      </div>
    </div>
  )
}

function RecentTasks({
  results,
  remember,
}: {
  results: Results
  remember: ReturnType<typeof useTaskPosition>
}) {
  const { list, visible, query, complete, summary, canLoad, loadLabel, more, clear } = results
  return (
    <section className="task-sheet" aria-label="最近任务">
      <HistoryToolbar results={results} />
      {visible.length ? (
        <>
          <div className="task-line task-legend" aria-hidden="true">
            <span>项目与脚本</span>
            <span>状态与显卡</span>
            <span>提交时间</span>
            <span>运行时长</span>
            <span />
          </div>
          {visible.map((record) => (
            <TrainingRow
              key={record.job.id}
              record={record}
              query={query}
              showOutput={!list.error}
              remember={remember}
            />
          ))}
        </>
      ) : (
        complete && (
          <EmptyState
            title="没有符合条件的任务"
            action={
              <button type="button" className="btn btn-secondary" onClick={clear}>
                清空筛选
              </button>
            }
          />
        )
      )}
      {summary && (
        <div className="task-older">
          <span className="muted small" role="status">
            {summary}
          </span>
          {canLoad && (
            <button
              type="button"
              disabled={list.loading}
              className="btn btn-small btn-secondary"
              onClick={more}
            >
              {loadLabel}
            </button>
          )}
        </div>
      )}
    </section>
  )
}
