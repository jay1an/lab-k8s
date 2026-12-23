import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError } from '../api'
import { isRunningJob, trainingID, trainingReason, trainingStatus } from '../api/training'
import type { TrainingJob } from '../api/training'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { draftFor, initialDraft, prefilled, showCommand, trainingSpec } from '../lib/trainingInput'
import type { TrainingDraft } from '../lib/trainingInput'
import { refreshPortalData } from '../lib/refresh'
import { formatDateTime } from '../lib/format'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Pill, Skeleton } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import './training.css'

const base = '/training'
const createPath = '/training/new'
const requestPath = '/requests/new?pool=gpu-standard'

export function TrainingPage({ create = false }: { create?: boolean }) {
  const access = useTrainingAccess()
  const { id } = useParams()
  const location = useLocation()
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

function TaskList() {
  const { api } = usePortal()
  const list = useAsync(() => api.listTrainingJobs!(), [api])
  const jobs = list.data?.items ?? []
  const active = jobs.find(isRunningJob)
  usePoll(list.reload, active ? 3500 : 30000, list.loading)
  const [filter, setFilter] = useState('all')
  const visible = jobs.filter(j => filter === 'all' || (filter === 'active' ? isRunningJob(j) : !isRunningJob(j)))
  return (
    <div className="tasks">
      <PageHeader title="GPU 任务" actions={active
        ? <Link className="btn btn-secondary" to={base + '/' + active.id}>查看当前任务</Link>
        : <Link className="btn btn-primary" to={createPath}>新建任务</Link>} />
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {!list.data && list.loading ? <Skeleton /> : null}
      {jobs.length ? <section className="task-sheet" aria-label="最近任务">
        <div className="task-toolbar">
          <div className="task-filters" role="group" aria-label="任务状态">
            {([['all', '全部'], ['active', '进行中'], ['done', '已结束']] as const).map(([value, label]) =>
              <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>)}
          </div>
          <button type="button" className="btn btn-ghost btn-small" onClick={list.reload}>刷新</button>
        </div>
        {visible.length ? <>
          <div className="task-line task-legend" aria-hidden="true"><span>项目与脚本</span><span>状态</span><span>提交时间</span><span>运行时长</span><span /></div>
          {visible.map(job => <Link className="task-line" key={job.id} to={base + '/' + job.id}>
            <span className="task-file"><strong>{job.spec.project}</strong><span>{job.spec.script}</span></span>
            <span><Status job={job} /></span>
            <time dateTime={job.created_at}>{formatDateTime(job.created_at)}</time>
            <span className="task-time">{duration(job)}</span>
            <span className="task-arrow" aria-hidden="true">›</span>
          </Link>)}
        </> : <EmptyState title="没有符合条件的任务" />}
      </section> : !list.error && list.data ? <section className="task-sheet task-welcome">
        <svg width="54" height="54" viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <rect x="9" y="9" width="30" height="30" rx="7" />
          <path d="M16 9V5M24 9V5M32 9V5M16 39v4M24 39v4M32 39v4M5 16h4M5 24h4M5 32h4m30-16h4m-4 8h4m-4 8h4" />
          <path d="m21 18 9 6-9 6z" fill="currentColor" strokeLinejoin="round" />
        </svg>
        <h2>在工作区写代码，按需用 GPU 训练</h2>
        <p>提交个人盘里的 Python 脚本。关掉工作区后任务继续运行，结束时自动释放显卡。</p>
        <Link className="btn btn-primary" to={createPath}>提交第一次训练</Link>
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
  const { api } = usePortal()
  const item = useAsync(() => api.getTrainingJob!(id), [api, id], id)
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
  const result = '~/LabRuns/' + id
  const canViewOutput = !!job.started_at || job.status === 'succeeded' || ['script_error','oom'].includes(job.reason ?? '')
  const spec = job.spec
  return <div className="tasks">
    <Link className="task-back" to={base}>‹ GPU 任务</Link>
    <PageHeader title={spec.project} actions={<>
      <span aria-live="polite"><Status job={job} /></span>
      {active ? <button className="btn btn-secondary" type="button" disabled={job.status === 'stopping'} onClick={() => setConfirm(true)}>取消任务</button>
        : <Link className="btn btn-primary" to={createPath + '?from=' + id}>再次运行</Link>}
    </>} />
    {item.error ? <ErrorState error={item.error} onRetry={item.reload} compact /> : null}
    {explanation ? <Alert tone={job.status === 'failed' ? 'danger' : 'info'} action={job.reason === 'waiting_for_quota'
        ? <Link to="/workspaces">管理工作区</Link> : null}>{explanation}</Alert> : null}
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
    {canViewOutput ? <section className="task-sheet task-location">
      <div><h2>个人盘中的输出</h2><code>{result}/project</code></div>
      <CopyButton value={result + '/project'} label="复制目录" />
      <Link className="btn btn-secondary" to="/workspaces">我的工作区</Link>
    </section> : null}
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
  const previous = useAsync(() => from && trainingID.test(from) ? api.getTrainingJob!(from) : Promise.resolve(null), [api, from], from ?? '')
  if (from && previous.loading && !previous.data) return <Skeleton />
  if (from && (!previous.data || previous.error instanceof ApiError && [403, 404].includes(previous.error.status))) return <NotFound />
  let draft = previous.data ? draftFor(previous.data.spec) : initialDraft
  let issue = ''
  if (hash && !from) {
    try { draft = prefilled(hash, me!.subject.username) }
    catch { issue = '终端传来的参数不完整，请重新填写。' }
  }
  return <TrainingForm initial={draft} issue={issue} />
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
  useVisibleMeRefresh()
  const list = useAsync(() => api.listTrainingJobs!(), [api])
  const active = list.data?.items.find(isRunningJob)
  usePoll(list.reload, active ? 4000 : 0, list.loading)
  if (!me) return null
  const username = me.subject.username
  const quota = me.usage.limits
  const available = me.usage.effective
  const grant = me.grants.find(g => g.spec.pool === 'gpu-standard' && g.state === 'ACTIVE' && Date.parse(g.valid_until) > Date.now())
  const needsGrant = quota.gpu_standard === 0 && !grant
  const blocked = me.home.status !== 'READY' || !me.home.quota.configured
  const closed = ['cpu', 'gpu-standard'].some(pool => !me.pools.find(p => p.id === pool)?.open)
  const lowQuota = (quota.cpu_millicores != null && draft.cpu * 1000 > quota.cpu_millicores) ||
    (quota.memory_bytes != null && draft.memory_gib * 2 ** 30 > quota.memory_bytes)
  const waiting = (available.cpu_millicores != null && draft.cpu * 1000 > available.cpu_millicores) ||
    (available.memory_bytes != null && draft.memory_gib * 2 ** 30 > available.memory_bytes)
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
    <Link className="task-back" to={base}>‹ GPU 任务</Link>
    <PageHeader title="新建 GPU 任务" />
    <form className="task-compose" onSubmit={submit}>
      <section className="task-sheet task-form">
        <h2>运行项目</h2>
        <Field label="项目目录" hint="工作区个人盘中的文件夹">
          <input autoComplete="off" spellCheck={false} aria-label="项目目录" value={draft.project} placeholder="例如 projects/resnet"
            onChange={e => update({ project: e.target.value })} required disabled={pending} />
        </Field>
        <Field label="运行命令" hint="在项目副本中执行，相对路径的输出会保存在副本里。">
          <input className="task-code" aria-label="运行命令" value={draft.command} onChange={e => update({ command: e.target.value })}
            placeholder="python train.py --epochs 20" spellCheck={false} autoComplete="off" required disabled={pending} />
        </Field>
        <label className="task-check"><input type="checkbox" checked={draft.requirements} disabled={pending}
          onChange={e => update({ requirements: e.target.checked })} />安装项目里的 requirements.txt</label>
        <Field label="只读数据目录（可选）" hint={draft.input.trim() ? '脚本可从 /input 读取数据。' : '大文件可单独挂载，不占用项目副本空间。'}>
          <input autoComplete="off" aria-label="只读数据目录" value={draft.input} placeholder="例如 data/flowers" spellCheck={false}
            onChange={e => update({ input: e.target.value })} disabled={pending} />
        </Field>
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
        <Field label="最长运行时间（分钟）" hint={grant ? '本次授权至 ' + formatDateTime(grant.valid_until) : '训练结束或达到时限后自动释放显卡。'}>
          <input type="number" aria-label="最长运行时间（分钟）" value={draft.minutes || ''} min="1" max="1440"
            onChange={e => update({ minutes: Number(e.target.value) })} disabled={pending} required />
        </Field>
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} compact /> :
          active ? <Alert><Link to={base + '/' + active.id}>已有任务进行中，查看进度</Link></Alert> :
          blocked ? <Alert><Link to="/storage">个人盘还未就绪，查看状态</Link></Alert> :
          closed ? <Alert>训练资源暂未开放。</Alert> :
          needsGrant ? <Alert>还没有可用的 GPU 授权。</Alert> :
          lowQuota ? <Alert tone="warning">所选配置超出账号额度，请减少核数或内存。</Alert> :
          waiting ? <Alert>当前 CPU 或内存不足，提交后将等待资源释放。</Alert> : null}
        {validation ? <Alert tone="danger">{validation}</Alert> : null}
        {error && !active ? <ErrorState error={error} compact /> : null}
        <div className="task-submit">
          {needsGrant && !active && !closed && !blocked ? <Link className="btn btn-primary" to={requestPath}>申请 GPU</Link>
            : <button className="btn btn-primary" type="submit" disabled={disabled}>{pending ? '提交中…' : '提交任务'}</button>}
          <Link className="btn btn-ghost" to={base}>取消</Link>
        </div>
      </section>
    </form>
  </div>
}
