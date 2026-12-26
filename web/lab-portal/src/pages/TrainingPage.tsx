import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Pencil, Plus, RefreshCw, Search, X } from 'lucide-react'
import { useTrainingHistory } from '../hooks/useTrainingHistory'
import { useVisiblePoll } from '../hooks/useVisiblePoll'
import { TrainingForm } from '../components/TrainingForm'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { hasTrainingOutput, isRunningJob, trainingID, trainingReason, trainingStatus } from '../api/training'
import type { TrainingJob } from '../api/training'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useHasTaskDraft } from '../portal/TaskDraft'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { displayProject, draftFor, exampleDraft, initialDraft, prefilled, showCommand, showScript } from '../lib/trainingInput'
import { useTrackJob } from '../portal/TrainingProgress'
import { TaskBell } from '../components/TaskAlerts'
import { approvedRun, fitApproval, newTrainingDraft, trainingCapacity } from '../lib/trainingCapacity'
import { jobGPU } from '../lib/trainingHardware'
import { clearTrainingEntry, readTrainingEntry } from '../lib/trainingEntry'
import { formatDateTime } from '../lib/format'
import { Alert, EmptyState, ErrorState, Modal, PageHeader, Pill, Skeleton } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { ResultShortcut, TrainingOutput } from '../components/TrainingOutput'
import { OccupiedWorkspaces } from '../components/OccupiedWorkspaces'
import './training.css'

const base = '/training'
const createPath = '/training/new'

export function TrainingPage({ create = false }: { create?: boolean }) {
  const access = useTrainingAccess()
  const { id } = useParams()
  const location = useLocation()
  useEffect(() => {
    if (!access.pending && !access.enabled && !access.error) clearTrainingEntry()
  }, [access.enabled, access.pending, access.error])
  if (access.pending) return <Skeleton />
  if (!access.enabled && access.error) return <ErrorState error={access.error} onRetry={access.retry} />
  if (!access.enabled) return <EmptyState title="当前账号未开通 GPU 任务" action={<Link to="/workspaces">我的工作区</Link>} />
  if (create) return <NewTask key={location.key} />
  if (id) return trainingID.test(id) ? <TaskDetail id={id} key={id} /> : <NotFound />
  return <TaskList />
}

function NotFound() {
  return <EmptyState title="找不到这次任务" action={<Link to={base}>返回 GPU 任务</Link>} />
}

function Status({ job }: { job: TrainingJob }) {
  const tone = job.status === 'failed' || job.status === 'timed_out' ? 'danger'
    : job.status === 'succeeded' ? 'success' : isRunningJob(job) ? 'info' : 'neutral'
  return <Pill tone={tone}>{trainingStatus[job.status] || '待确认'}</Pill>
}

function elapsed(since: string, until?: string) {
  const seconds = Math.max(0, Math.floor(((until ? Date.parse(until) : Date.now()) - Date.parse(since)) / 1000))
  if (!Number.isFinite(seconds)) return '—'
  if (seconds < 60) return seconds + ' 秒'
  return Math.floor(seconds / 60) + ' 分 ' + seconds % 60 + ' 秒'
}

function duration(job: TrainingJob): string {
  if (!job.started_at) return '—'
  return elapsed(job.started_at, job.finished_at)
}

const filters = [
  ['all', '全部'], ['active', '进行中'], ['succeeded', '已完成'], ['failed', '失败或超时'], ['cancelled', '已取消'],
] as const

function TaskList() {
  const { linear } = useTrainingAccess()
  const { me } = usePortal()
  const sample = me && trainingCapacity(me, exampleDraft(1))
  const showSample = !linear || (sample && !sample.needsGrant && !sample.approval && !sample.lowQuota)
  const list = useTrainingHistory()
  const saved = useHasTaskDraft()
  const create = <Link className="btn btn-primary" to={createPath}>
    {saved ? <><Pencil />继续填写</> : <><Plus />新建任务</>}
  </Link>
  const jobs = list.data?.items ?? []
  const active = jobs.find(isRunningJob)
  useTrackJob(list.error ? null : active ?? jobs[0])
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const query = search.trim().toLocaleLowerCase()
  const visible = jobs.filter(j => {
    if (filter !== 'all' && !(filter === 'active' ? isRunningJob(j)
      : filter === 'failed' ? ['failed', 'timed_out'].includes(j.status) : j.status === filter)) return false
    return !query || [displayProject(j.spec), showCommand(j.spec), jobGPU(j), j.placement?.node ?? ''].some(v => v.toLocaleLowerCase().includes(query))
  })
  const clear = () => { setFilter('all'); setSearch('') }
  return (
    <div className="tasks">
      <PageHeader title="GPU 任务" actions={<>
        {jobs.length > 0 && <button type="button" className="btn btn-ghost icon-button" title="刷新" aria-label="刷新"
          onClick={list.reload} disabled={list.loading}><RefreshCw /></button>}
        {active ? <Link className="btn btn-secondary" to={base + '/' + active.id}>查看当前任务</Link>
          : jobs.length ? create : null}
      </>} />
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {!list.data && list.loading ? <Skeleton /> : null}
      {jobs.length ? <section className="task-sheet" aria-label="最近任务">
        <div className="task-toolbar">
          <div className="task-filters" role="group" aria-label="任务状态">
            {filters.map(([value, label]) =>
              <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>)}
          </div>
          <select className="task-select" value={filter} aria-label="任务状态" onChange={e => setFilter(e.target.value)}>
            {filters.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
          <div className="ws-search">
            <Search aria-hidden="true" />
            <input type="search" value={search} placeholder="项目、脚本或参数" aria-label="搜索任务" onChange={e => setSearch(e.target.value)} />
            {search && <button type="button" aria-label="清空搜索" className="icon-button" onClick={() => setSearch('')}><X /></button>}
          </div>
        </div>
        {visible.length ? <>
          <div className="task-line task-legend" aria-hidden="true"><span>项目与脚本</span><span>状态</span><span>提交时间</span><span>运行时长</span><span /></div>
          {visible.map(job => <div key={job.id} className="task-line">
            <Link className="task-entry" to={base + '/' + job.id}>
              <span className="task-file"><strong>{displayProject(job.spec)}</strong><span>{showScript(job.spec)}</span>
                {(job.spec.gpu_count ?? 1) > 1 && <small>{jobGPU(job)} · {job.spec.launcher === 'torchrun' ? 'DDP' : 'Python'}</small>}</span>
              <span><Status job={job} /></span>
              <time dateTime={job.created_at}>{formatDateTime(job.created_at)}</time>
              <span className="task-time">{duration(job)}</span>
              <ChevronRight className="task-arrow" aria-hidden="true" />
            </Link>
            {!list.error && <ResultShortcut job={job} />}
          </div>)}
        </> : <EmptyState title="没有符合条件的任务"
          action={<button type="button" className="btn btn-secondary" onClick={clear}>清空筛选</button>} />}
        {list.loadMore && <div className="task-older">
          <span className="muted small" role="status">{filter !== 'all' || query ? `已加载的 ${jobs.length} 条中匹配 ${visible.length} 条` : `已加载 ${jobs.length} 条`}</span>
          <button type="button" disabled={list.loading} className="btn btn-small btn-secondary" onClick={list.loadMore}>
            {list.more ? '加载中…' : '加载更早的任务'}
          </button>
        </div>}
      </section> : !list.error && list.data ? <section className="task-sheet task-welcome">
        <svg width="54" height="54" viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <rect x="9" y="9" width="30" height="30" rx="7" />
          <path d="M16 9V5M24 9V5M32 9V5M16 39v4M24 39v4M32 39v4M5 16h4M5 24h4M5 32h4m30-16h4m-4 8h4m-4 8h4" />
          <path d="m21 18 9 6-9 6z" fill="currentColor" strokeLinejoin="round" />
        </svg>
        <h2>{saved ? '有一个任务尚未提交' : '还没有 GPU 任务'}</h2>
        {!saved && <p>提交 Python 脚本，训练结束自动释放显卡。</p>}
        {create}
        {!saved && showSample && <Link to={linear ? createPath + '?example=linear' : '/guide?topic=training'}>用示例跑第一次训练</Link>}
      </section> : null}
    </div>
  )
}

function Logs({ job }: { job: TrainingJob }) {
  const box = useRef<HTMLPreElement>(null)
  const follow = useRef(true)
  useEffect(() => {
    if (box.current && follow.current) box.current.scrollTop = box.current.scrollHeight
  }, [job.log_tail])
  return <section className="task-log" aria-label="运行日志">
    <div><h2>运行日志</h2>{job.log_tail ? <CopyButton value={job.log_tail} label="复制日志" /> : null}</div>
    <pre tabIndex={0} ref={box} onScroll={e => {
      const el = e.currentTarget
      follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
    }}>{job.log_tail || (isRunningJob(job) ? '等待输出…' : '本次任务没有可显示的输出。')}</pre>
  </section>
}

function TaskDetail({ id }: { id: string }) {
  const { api, me, releasing } = usePortal()
  const item = useAsync(async () => {
    const value = await api.getTrainingJob!(id)
    if (value.id !== id) throw Error('任务记录不匹配')
    return value
  }, [api, id], id)
  const [confirm, setConfirm] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const job = item.data
  const active = !!job && isRunningJob(job)
  useTrackJob(item.error ? null : job)
  useEffect(() => { if (!active) setConfirm(false) }, [active])
  useVisiblePoll(item.reload, active || (item.error && !job) ? (item.error ? 10000 : 2400) : 0, item.loading)
  const close = useCallback(() => { if (!saving) setConfirm(false) }, [saving])
  async function cancel() {
    if (saving || !active) return
    setError(null)
    setSaving(true)
    try {
      await api.cancelTraining!(id, crypto.randomUUID())
      setConfirm(false)
      item.reload()
    } catch (e) { setError(e) } finally { setSaving(false) }
  }
  if (item.error instanceof ApiError && [403, 404].includes(item.error.status)) return <NotFound />
  if (!job) return item.error ? <ErrorState error={item.error} onRetry={item.reload} /> : <Skeleton />
  const explanation = trainingReason(job)
  const canViewOutput = hasTrainingOutput(job)
  const spec = job.spec
  const quotaBlocked = active && job.reason === 'waiting_for_quota' && !item.error
  const missing = quotaBlocked && me ? trainingCapacity(me, spec).waiting : []
  return <div className="tasks">
    <Link className="task-back" to={base}><ChevronLeft />GPU 任务</Link>
    <PageHeader title={displayProject(spec)} actions={<>
      <span aria-live="polite"><Status job={job} /></span>
      {active && job.status !== 'stopping' && <TaskBell id={id} />}
      {active ? <button className="btn btn-secondary" type="button" disabled={job.status === 'stopping'} onClick={() => setConfirm(true)}>取消任务</button>
        : <Link className="btn btn-primary" to={createPath + '?from=' + id}>再次运行</Link>}
    </>} />
    {item.error ? <ErrorState error={item.error} onRetry={item.reload} compact /> : null}
    {quotaBlocked ? <>
      <Alert action={<Link to="/workspaces" target="_blank" rel="noopener noreferrer">管理工作区</Link>}>
        {releasing?.length ? '正在核对额度…' : missing.length
          ? '正在等待 ' + missing.join('、') + ' 额度，释放后自动继续。' : '正在等待可用额度，释放后自动继续。'}
      </Alert>
      {!!missing.length && <OccupiedWorkspaces gpuOnly={missing.length === 1 && missing[0] === 'GPU'} />}
    </> : explanation ? <Alert tone={job.status === 'failed' ? 'danger' : 'info'}>{explanation}</Alert> : null}
    <section className="task-sheet task-info">
      <div className="task-command"><code>{showCommand(spec)}</code><CopyButton label="复制命令" value={showCommand(spec)} /></div>
      <dl>
        <div><dt>显卡</dt><dd>{jobGPU(job)}</dd></div>
        <div><dt>启动方式</dt><dd>{spec.launcher === 'torchrun' ? 'torchrun · DDP' : 'Python'}</dd></div>
        {job.placement && <div><dt>{job.placement.confirmed ? '运行节点' : '计划节点'}</dt><dd>{job.placement.node}</dd></div>}
        <div><dt>资源</dt><dd>{spec.cpu} 核 · {spec.memory_gib} GiB</dd></div>
        <div><dt>提交时间</dt><dd>{formatDateTime(job.created_at)}</dd></div>
        {job.status === 'queued' && job.queued_at
          ? <div><dt>已排队</dt><dd>{elapsed(job.queued_at)}</dd></div>
          : <div><dt>运行时长</dt><dd>{duration(job)}</dd></div>}
        {job.deadline ? <div><dt>最晚结束</dt><dd>{formatDateTime(job.deadline)}</dd></div> : null}
        {spec.input ? <div><dt>只读输入</dt><dd>{spec.input_source === 'exchange' ? '/exchange/' : '~/'}{spec.input}</dd></div> : null}
        {job.exit_code !== undefined ? <div><dt>退出码</dt><dd>{job.exit_code}</dd></div> : null}
      </dl>
      {job.placement && <div className="task-runtime" aria-label="训练环境">
        <strong>PyTorch {job.placement.pytorch}</strong>
        <span>CUDA {job.placement.cuda}</span><span>cuDNN {job.placement.cudnn}</span>
        <span>Python {job.placement.python}</span>
        <span>驱动 {job.placement.driver}</span><span>算力 {job.placement.compute_capability}</span>
        <CopyButton label="复制镜像摘要" value={job.placement.image_digest} />
      </div>}
    </section>
    <Logs job={job} />
    {canViewOutput && !item.error ? <TrainingOutput id={id} finished={!active} /> : null}
    {confirm && active ? <Modal title="取消这次 GPU 任务？" onClose={close} footer={<>
      <button className="btn btn-secondary" type="button" disabled={saving} onClick={close}>继续运行</button>
      <button className="btn btn-danger" type="button" disabled={saving} onClick={cancel}>{saving ? '正在取消…' : '确认取消'}</button>
    </>}>
      <p>{displayProject(spec)} 将停止执行，已写入个人盘的文件会保留。</p>
      {error ? <ErrorState error={error} compact /> : null}
    </Modal> : null}
  </div>
}

function NewTask() {
  const { api, me } = usePortal()
  const [query] = useSearchParams()
  const { hash, state } = useLocation()
  const from = query.get('from')
  const { linear } = useTrainingAccess()
  const returned = query.get('draft')
  const [terminal] = useState(() => returned && !hash && !from && me ? readTrainingEntry(returned, me.subject.username) : null)
  useEffect(() => { clearTrainingEntry() }, [])
  const previous = useAsync(() => from && trainingID.test(from) ? api.getTrainingJob!(from) : Promise.resolve(null), [api, from], from ?? '')
  if (from && previous.loading && !previous.data) return <Skeleton />
  if (from && previous.error && !(previous.error instanceof ApiError && [403,404].includes(previous.error.status))) {
    return <ErrorState error={previous.error} onRetry={previous.reload} />
  }
  if (from && (!previous.data || previous.data.id !== from || previous.error)) return <NotFound />
  const preferred = !from && !hash && !returned && !query.has('example') && typeof state?.selectedApproval === 'string'
    ? state.selectedApproval : undefined
  const approved = me && approvedRun(me, preferred)
  let draft = previous.data ? draftFor(previous.data.spec) : terminal ?? (me ? newTrainingDraft(me) : initialDraft)
  if (approved) draft = { ...initialDraft, ...fitApproval(initialDraft, approved) }
  let issue = returned && !terminal && !from && !hash ? '未能恢复训练参数，请重新打开终端链接或手动填写。' : ''
  if (linear && query.get('example') === 'linear' && !from && !returned && !hash) draft = { ...initialDraft, example: 1 }
  if (hash && !from) {
    try { draft = prefilled(hash, me!.subject.username) }
    catch { issue = '终端传来的参数不完整，请重新填写。' }
  }
  return <TrainingForm initial={draft} issue={issue} preferred={preferred} resume={!from && !returned && !hash} />
}
