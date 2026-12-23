import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowUpRight, ChevronLeft, ChevronRight, History, Plus, RefreshCw, Search, X } from 'lucide-react'
import { useTrainingHistory } from '../hooks/useTrainingHistory'
import { useStorageAccess } from '../hooks/useStorageAccess'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { isRunningJob, trainingID, trainingReason, trainingStatus } from '../api/training'
import type { TrainingJob } from '../api/training'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { draftFor, initialDraft, prefilled, showCommand, showScript, trainingPaths, trainingSpec } from '../lib/trainingInput'
import type { TrainingDraft } from '../lib/trainingInput'
import { refreshPortalData } from '../lib/refresh'
import { trainingCapacity, trainingRequest } from '../lib/trainingCapacity'
import { clearTrainingEntry, readTrainingEntry } from '../lib/trainingEntry'
import { formatDateTime } from '../lib/format'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Pill, Skeleton } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { TrainingOutput } from '../components/TrainingOutput'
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

function usePoll(reload: () => void, delay: number, loading: boolean) {
  useEffect(() => {
    if (!delay || loading) return
    const tick = () => { if (document.visibilityState !== 'hidden') reload() }
    const timer = window.setInterval(tick, delay)
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [reload, delay, loading])
}

function Status({ job }: { job: TrainingJob }) {
  const tone = job.status === 'failed' || job.status === 'timed_out' ? 'danger'
    : job.status === 'succeeded' ? 'success' : isRunningJob(job) ? 'info' : 'neutral'
  return <Pill tone={tone}>{trainingStatus[job.status] || '待确认'}</Pill>
}

function duration(job: TrainingJob): string {
  if (!job.started_at) return '—'
  const seconds = Math.max(0, Math.floor(((job.finished_at ? Date.parse(job.finished_at) : Date.now()) - Date.parse(job.started_at)) / 1000))
  if (seconds < 60) return seconds + ' 秒'
  return Math.floor(seconds / 60) + ' 分 ' + seconds % 60 + ' 秒'
}

const filters = [
  ['all', '全部'], ['active', '进行中'], ['succeeded', '已完成'], ['failed', '失败或超时'], ['cancelled', '已取消'],
] as const

function TaskList() {
  const list = useTrainingHistory()
  const jobs = list.data?.items ?? []
  const active = jobs.find(isRunningJob)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const query = search.trim().toLocaleLowerCase()
  const visible = jobs.filter(j => {
    if (filter !== 'all' && !(filter === 'active' ? isRunningJob(j)
      : filter === 'failed' ? ['failed', 'timed_out'].includes(j.status) : j.status === filter)) return false
    return !query || [j.spec.project, showCommand(j.spec)].some(v => v.toLocaleLowerCase().includes(query))
  })
  const clear = () => { setFilter('all'); setSearch('') }
  return (
    <div className="tasks">
      <PageHeader title="GPU 任务" actions={<>
        {jobs.length > 0 && <button type="button" className="btn btn-ghost icon-button" title="刷新" aria-label="刷新"
          onClick={list.reload} disabled={list.loading}><RefreshCw /></button>}
        {active ? <Link className="btn btn-secondary" to={base + '/' + active.id}>查看当前任务</Link>
          : jobs.length ? <Link className="btn btn-primary" to={createPath}><Plus />新建任务</Link> : null}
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
          {visible.map(job => <Link className="task-line" key={job.id} to={base + '/' + job.id}>
            <span className="task-file"><strong>{job.spec.project}</strong><span>{showScript(job.spec)}</span></span>
            <span><Status job={job} /></span>
            <time dateTime={job.created_at}>{formatDateTime(job.created_at)}</time>
            <span className="task-time">{duration(job)}</span>
            <ChevronRight className="task-arrow" aria-hidden="true" />
          </Link>)}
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
        <h2>还没有 GPU 任务</h2>
        <p>提交个人盘里的 Python 脚本，训练结束自动释放显卡。</p>
        <Link className="btn btn-primary" to={createPath}><Plus />新建任务</Link>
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
  const tracked = useRef(false)
  useEffect(() => {
    if (!job) return
    if (tracked.current && !active) {
      setConfirm(false)
      refreshPortalData()
    }
    tracked.current = active
  }, [active, job])
  usePoll(item.reload, active || (item.error && !job) ? (item.error ? 10000 : 2400) : 0, item.loading)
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
  const canViewOutput = !!job.started_at || job.status === 'succeeded' || ['script_error','oom'].includes(job.reason ?? '')
  const spec = job.spec
  const quotaBlocked = active && job.reason === 'waiting_for_quota' && !item.error
  const missing = quotaBlocked && me ? trainingCapacity(me, draftFor(spec)).waiting : []
  return <div className="tasks">
    <Link className="task-back" to={base}><ChevronLeft />GPU 任务</Link>
    <PageHeader title={spec.project} actions={<>
      <span aria-live="polite"><Status job={job} /></span>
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
        <div><dt>训练环境</dt><dd>PyTorch · T4 × 1</dd></div>
        <div><dt>资源</dt><dd>{spec.cpu} 核 · {spec.memory_gib} GiB</dd></div>
        <div><dt>提交时间</dt><dd>{formatDateTime(job.created_at)}</dd></div>
        <div><dt>运行时长</dt><dd>{duration(job)}</dd></div>
        {job.deadline ? <div><dt>最晚结束</dt><dd>{formatDateTime(job.deadline)}</dd></div> : null}
        {spec.input ? <div><dt>只读输入</dt><dd>~/{spec.input}</dd></div> : null}
        {job.exit_code !== undefined ? <div><dt>退出码</dt><dd>{job.exit_code}</dd></div> : null}
      </dl>
    </section>
    <Logs job={job} />
    {canViewOutput && !item.error ? <TrainingOutput id={id} finished={!active} /> : null}
    {confirm && active ? <Modal title="取消这次 GPU 任务？" onClose={close} footer={<>
      <button className="btn btn-secondary" type="button" disabled={saving} onClick={close}>继续运行</button>
      <button className="btn btn-danger" type="button" disabled={saving} onClick={cancel}>{saving ? '正在取消…' : '确认取消'}</button>
    </>}>
      <p>{spec.project} 将停止执行，已写入个人盘的文件会保留。</p>
      {error ? <ErrorState error={error} compact /> : null}
    </Modal> : null}
  </div>
}

function NewTask() {
  const { api, me } = usePortal()
  const [query] = useSearchParams()
  const { hash } = useLocation()
  const from = query.get('from')
  const returned = query.get('draft')
  const [terminal] = useState(() => returned && !hash && !from && me ? readTrainingEntry(returned, me.subject.username) : null)
  useEffect(() => { clearTrainingEntry() }, [])
  const previous = useAsync(() => from && trainingID.test(from) ? api.getTrainingJob!(from) : Promise.resolve(null), [api, from], from ?? '')
  if (from && previous.loading && !previous.data) return <Skeleton />
  if (from && previous.error && !(previous.error instanceof ApiError && [403,404].includes(previous.error.status))) {
    return <ErrorState error={previous.error} onRetry={previous.reload} />
  }
  if (from && (!previous.data || previous.data.id !== from || previous.error)) return <NotFound />
  let draft = previous.data ? draftFor(previous.data.spec) : terminal ?? initialDraft
  let issue = returned && !terminal && !from && !hash ? '未能恢复训练参数，请重新打开终端链接或手动填写。' : ''
  if (hash && !from) {
    try { draft = prefilled(hash, me!.subject.username) }
    catch { issue = '终端传来的参数不完整，请重新填写。' }
  }
  return <TrainingForm initial={draft} issue={issue} />
}

function InputLocation({ draft, user }: { draft: TrainingDraft; user: string }) {
  if (draft.input.trim() && draft.project.trim()) {
    try {
      const { input, nested } = trainingPaths(draft, user)
      return <><bdi>~/{input}</bdi>{nested ? ' · 可用相对路径或 /input，不复制数据。' : ' · 通过 /input 读取。'}</>
    } catch (error) {
      if (error instanceof Error) return <span className="field-error">{error.message}</span>
    }
  }
  return draft.inputBase === 'project' ? '可用相对路径或 /input 读取。' : '训练时通过 /input 读取。'
}

function TrainingForm({ initial, issue }: { initial: TrainingDraft; issue: string }) {
  const { api, me } = usePortal()
  const navigate = useNavigate()
  const [draft, setDraft] = useState(initial)
  const [pending, setPending] = useState(false)
  const [validation, setValidation] = useState(issue)
  const [error, setError] = useState<unknown>(null)
  const lock = useRef(false)
  const attempt = useRef({ payload: '', key: '' })
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [])
  useVisibleMeRefresh(20_000)
  const list = useAsync(() => api.listTrainingJobs!({ limit: 12 }), [api, me?.subject.coder_user_id], me?.subject.coder_user_id)
  const { access } = useStorageAccess()
  const [reuse, setReuse] = useState(false)
  const recent = list.error ? [] : list.data?.items.filter(job => !isRunningJob(job)) ?? []
  const active = list.data?.items.find(isRunningJob)
  usePoll(list.reload, active ? 4000 : 30000, list.loading)
  if (!me) return null
  const username = me.subject.username
  const { needsGrant, lowQuota, waiting, expires } = trainingCapacity(me,draft)
  const blocked = me.home.status !== 'READY' || !me.home.quota.configured
  const closed = ['cpu', 'gpu-standard'].some(pool => !me.pools.find(p => p.id === pool)?.open)
  const disabled = pending || !!active || !list.data || !!list.error || needsGrant || blocked || closed || lowQuota
  function update(change: Partial<TrainingDraft>) {
    setDraft(last => ({ ...last, ...change }))
    setValidation('')
    setError(null)
  }
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (lock.current || disabled) return
    let spec
    try { spec = trainingSpec(draft, username) }
    catch (e) { setValidation(e instanceof Error ? e.message : '请检查任务参数。'); return }
    lock.current = true
    setPending(true)
    setError(null)
    try {
      const payload = JSON.stringify(spec)
      if (attempt.current.payload !== payload) attempt.current = { payload, key: crypto.randomUUID() }
      const job = await api.submitTraining!(spec, attempt.current.key)
      if (!job || !trainingID.test(job.id)) throw Error()
      if (live.current) {
        navigate(base + '/' + job.id, { replace: true })
        refreshPortalData()
      }
    } catch (e) {
      if (live.current) {
        setError(e)
        list.reload()
      }
    } finally {
      lock.current = false
      if (live.current) setPending(false)
    }
  }
  return <div className="tasks">
    <Link className="task-back" to={base}><ChevronLeft />GPU 任务</Link>
    <PageHeader title="新建 GPU 任务" />
    <form className="task-compose" onSubmit={submit}>
      <section className="task-sheet task-form">
        <div className="task-form-heading">
          <h2>运行项目</h2>
          {!!recent.length && <button className="btn btn-ghost btn-small" type="button" disabled={pending}
            onClick={() => setReuse(true)}><History />复用参数</button>}
        </div>
        <Field label="项目目录" hint="个人盘里的项目，代码限 512 MiB。">
          <input autoComplete="off" spellCheck={false} aria-label="项目目录" value={draft.project} placeholder="例如 projects/resnet"
            onChange={e => update({ project: e.target.value })} required disabled={pending} />
        </Field>
        <Field label="运行命令" hint="在项目副本中运行，原文件保留。">
          <input className="task-code" aria-label="运行命令" value={draft.command} onChange={e => update({ command: e.target.value })}
            placeholder="python train.py --epochs 20" spellCheck={false} autoComplete="off" required disabled={pending} />
        </Field>
        <label className="task-check"><input type="checkbox" checked={draft.requirements} disabled={pending}
          onChange={e => update({ requirements: e.target.checked })} />安装项目里的 requirements.txt</label>
        <div className="field">
          <label className="field-label" htmlFor="task-input">只读数据目录（可选）</label>
          <div className="task-input-path">
            <select aria-label="数据目录位置" value={draft.inputBase} disabled={pending}
              onChange={e => update({ inputBase: e.target.value === 'project' ? 'project' : 'home' })}>
              <option value="home">个人盘</option>
              <option value="project">项目内</option>
            </select>
            <input id="task-input" autoComplete="off" aria-label="只读数据目录" aria-describedby="task-input-location"
              value={draft.input} placeholder={draft.inputBase === 'project' ? '例如 data' : '例如 data/flowers'}
              spellCheck={false} onChange={e => update({ input: e.target.value })} disabled={pending} />
          </div>
          <div id="task-input-location" className="field-hint"><InputLocation draft={draft} user={username} /></div>
        </div>
        {(access?.datasets || access?.models) && <div className="task-public">
          <span>公共只读目录</span>
          {access.datasets && <code>/datasets</code>}
          {access.models && <code>/models</code>}
        </div>}
      </section>
      <section className="task-sheet task-form">
        <h2>训练资源</h2>
        <div className="task-hardware"><strong>NVIDIA T4 · 16 GB</strong><span>1 张 · PyTorch</span></div>
        <div className="task-fields">
          <Field label="CPU（核）"><input type="number" min="1" max="8" required value={draft.cpu || ''} disabled={pending}
            onChange={e => update({ cpu: Number(e.target.value) })} /></Field>
          <Field label="内存（GiB）"><input type="number" min="2" max="32" required value={draft.memory_gib || ''} disabled={pending}
            onChange={e => update({ memory_gib: Number(e.target.value) })} /></Field>
        </div>
        <Field label="最长运行时间（分钟）" hint={expires ? '临时授权至 ' + formatDateTime(expires) + '，到期会停止训练。' : '训练结束或达到时限后自动释放显卡。'}>
          <input type="number" aria-label="最长运行时间（分钟）" value={draft.minutes || ''} min="1" max="1440"
            onChange={e => update({ minutes: Number(e.target.value) })} disabled={pending} required />
        </Field>
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} compact /> :
          active ? <Alert><Link to={base + '/' + active.id}>已有任务进行中，查看进度</Link></Alert> :
          blocked ? <Alert><Link to="/storage">个人盘还未就绪，查看状态</Link></Alert> :
          closed ? <Alert>训练资源暂未开放。</Alert> :
          needsGrant ? <Alert>还没有可用的 GPU 授权。</Alert> :
          lowQuota ? <Alert tone="warning">所选配置超出账号额度，请减少核数或内存。</Alert> :
          waiting.length ? <Alert action={<Link to="/workspaces" target="_blank" rel="noopener">管理工作区</Link>}>
            {waiting.join('、')} 额度已占用，提交后将排队等待释放。
          </Alert> : null}
        {validation ? <Alert tone="danger">{validation}</Alert> : null}
        {error && !active ? <ErrorState error={error} compact /> : null}
        <div className="task-submit">
          {needsGrant && !active && !closed && !blocked ? <Link className="btn btn-primary" to={trainingRequest(draft.minutes)} target="_blank" rel="noopener noreferrer">申请 GPU<ArrowUpRight /></Link>
            : <button className="btn btn-primary" type="submit" disabled={disabled}>{pending ? '提交中…' : '提交任务'}</button>}
          <Link className="btn btn-ghost" to={base}>取消</Link>
        </div>
      </section>
    </form>
    {reuse && !!recent.length && <Modal title="复用任务参数" onClose={() => setReuse(false)} footer={
      <button type="button" className="btn btn-secondary" onClick={() => setReuse(false)}>取消</button>
    }>
      <div className="task-recent">
        {recent.map(job => <button type="button" key={job.id} onClick={() => {
          update(draftFor(job.spec))
          setReuse(false)
        }}>
          <span className="task-file"><strong>{job.spec.project}</strong><span>{showCommand(job.spec)}</span>
            <small>{formatDateTime(job.created_at)} · {job.spec.minutes} 分钟</small>
          </span>
          <span>填入</span>
        </button>)}
      </div>
    </Modal>}
  </div>
}
