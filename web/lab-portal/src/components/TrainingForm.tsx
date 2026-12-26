import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ArrowUpRight, ChevronLeft, History } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { isRunningJob, trainingID, type TrainingSpec } from '../api/training'
import { useAsync } from '../hooks/useAsync'
import { hasProjectViews, hasCloudExchange } from '../lib/storageAccess'
import { useStorageAccess } from '../portal/StorageAccess'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useVisiblePoll } from '../hooks/useVisiblePoll'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { useTaskDraft } from '../portal/TaskDraft'
import { useTrackJob, useTrainingProgress } from '../portal/TrainingProgress'
import { displayProject, distributedCommand, draftFor, exampleDraft, showCommand, trainingSpec } from '../lib/trainingInput'
import type { TrainingDraft } from '../lib/trainingInput'
import { refreshPortalData } from '../lib/refresh'
import { approvedRun, fitApproval, poolFor, trainingCapacity, trainingRequest } from '../lib/trainingCapacity'
import { hardwareSelection } from '../lib/trainingHardware'
import { TrainingHardware } from './TrainingHardware'
import { formatDateTime, formatDuration } from '../lib/format'
import { Alert, ErrorState, Field, Modal, PageHeader } from './ui'
import { ExampleResources, TrainingExample } from './TrainingExample'
import { TrainingFiles } from './TrainingFiles'

const base = '/training'

export function TrainingForm({ initial, issue, resume, preferred }: {
  initial: TrainingDraft
  issue: string
  resume: boolean
  preferred?: string
}) {
  const { api, me } = usePortal()
  const navigate = useNavigate()
  const { draft: saved, resumed, pending, change, start, finish, discard } = useTaskDraft(initial, resume)
  const [validation, setValidation] = useState(resumed ? '' : issue)
  const [error, setError] = useState<unknown>(null)
  const lock = useRef(false)
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [])
  useVisibleMeRefresh(20_000)
  const list = useAsync(() => api.listTrainingJobs!({ limit: 12 }), [api, me?.subject.coder_user_id], me?.subject.coder_user_id)
  const storage = useStorageAccess()
  const { access } = storage
  const training = useTrainingAccess()
  const draft = saved.example ? exampleDraft(saved.example) : saved
  const hardware = hardwareSelection(training, draft)
  const exchange = training.exchange && !!access?.exchange_bytes
  useVisiblePoll(training.retry, training.profiles ? 15_000 : 0, training.pending)
  useEffect(() => { if (training.profiles) training.retry() }, [training.retry, !!training.profiles])
  const unavailable = !exchange && (draft.projectBase === 'exchange' || (draft.inputBase === 'exchange' && !!draft.input.trim()))
  const [review, setReview] = useState<TrainingSpec | null>(null)
  const [reuse, setReuse] = useState(false)
  const recent = list.error ? [] : list.data?.items.filter(job => !isRunningJob(job)) ?? []
  const active = list.data?.items.find(isRunningJob)
  const { observe } = useTrainingProgress()
  useTrackJob(list.error ? null : active ?? list.data?.items[0])
  useVisiblePoll(list.reload, active ? 4000 : 30000, list.loading)
  if (!me) return null
  const username = me.subject.username
  const { needsGrant, lowQuota, waiting, expires, startBy, approval } = trainingCapacity(me, draft, preferred)
  const selected = approvedRun(me, preferred)
  const blocked = me.home.status !== 'READY' || !me.home.quota.configured
  const closed = ['cpu', poolFor(draft.gpu_tier)].some(pool => !me.pools.find(p => p.id === pool)?.open)
  const unsupported = (draft.example && !training.linear ? '示例暂不可用，请切换到自己的项目。' : '') || hardware.unavailable || (/^\s*torchrun(?:\s|$)/.test(draft.command)
    ? '请填写脚本和参数，在训练资源中选择张数和启动方式。' : '')
  const disabled = !!unsupported || unavailable || pending || !!active || !list.data || !!list.error || needsGrant || blocked || closed || lowQuota
  const confirmed = review && approval && review.training_grant_id === approval.id && !disabled ? approval : null
  function update(patch: Partial<TrainingDraft>) {
    const launcher = hardware.ddp && !patch.example && patch.command ? distributedCommand(patch.command) : undefined
    change(launcher ? { ...patch, ...launcher } : patch)
    setValidation('')
    setError(null)
  }
  function submit(e: FormEvent) {
    e.preventDefault()
    if (lock.current || disabled) return
    let spec
    if (hardware.issue) { setValidation(hardware.issue); return }
    try { spec = trainingSpec({ ...draft, ...hardware.request }, username) }
    catch (e) { setValidation(e instanceof Error ? e.message : '请检查任务参数。'); return }
    if (approval) setReview({ ...spec, training_grant_id: approval.id })
    else void send(spec)
  }
  async function send(spec: TrainingSpec) {
    if (lock.current || disabled || spec.training_grant_id !== approval?.id) return
    lock.current = true
    setReview(null)
    setError(null)
    let key = ''
    try {
      key = start(JSON.stringify(spec))
      const job = await api.submitTraining!(spec, key)
      if (!job || !trainingID.test(job.id)) throw Error()
      finish(key, true)
      observe(job)
      if (live.current) {
        navigate(base + '/' + job.id, { replace: true })
      }
      refreshPortalData()
    } catch (e) {
      if (key) finish(key, false)
      if (live.current) {
        setError(e)
        list.reload()
      }
    } finally {
      lock.current = false
    }
  }
  return <div className="tasks">
    <Link className="task-back" to={base}><ChevronLeft />GPU 任务</Link>
    <PageHeader title="新建 GPU 任务" />
    <form className="task-compose" onSubmit={submit}>
      <section className="task-sheet task-form">
        <div className="task-form-heading">
          <h2>{draft.example ? '运行示例' : '运行项目'}</h2>
          {(training.linear || draft.example) && <button type="button" className="btn btn-ghost btn-small" disabled={pending}
            onClick={() => update({ example: draft.example ? undefined : 1 })}>
            {draft.example ? '返回我的项目' : '试用示例'}
          </button>}
          {!draft.example && !!recent.length && <button className="btn btn-ghost btn-small" type="button" disabled={pending}
            onClick={() => setReuse(true)}><History />复用参数</button>}
        </div>
        {draft.example ? <TrainingExample cards={draft.example} selection={hardware} pending={pending}
          change={example => update({ example })} /> : <>
          <TrainingFiles draft={draft} update={update} pending={pending} exchange={exchange}
            cloudExchange={hasCloudExchange(access)} projects={hasProjectViews(access, exchange)}
            owner={me.subject.coder_user_id} user={username} />
          {unavailable && <Alert tone="warning" action={storage.error ?
            <button type="button" className="btn btn-small btn-secondary" onClick={storage.retry}>重试</button> : null}>
            {storage.loading ? '正在确认网盘权限…' : '暂时无法使用“我的实验文件”。请检查网盘连接或改用个人盘。'}
          </Alert>}
          {(access?.datasets || access?.models) && <div className="task-public">
            <span>公共只读目录</span>
            {access.datasets && <code>/datasets</code>}
            {access.models && <code>/models</code>}
          </div>}
        </>}
      </section>
      <section className="task-sheet task-form">
        <h2>训练资源</h2>
        {draft.example ? <ExampleResources selection={hardware} stale={!!training.error} /> : <>
          <TrainingHardware draft={draft} update={update} pending={pending} selection={hardware} stale={!!training.error} />
          <div className="task-fields">
            <Field label="CPU（核）"><input type="number" min="1" max="8" required value={draft.cpu || ''} disabled={pending}
              onChange={e => update({ cpu: Number(e.target.value) })} /></Field>
            <Field label="内存（GiB）"><input type="number" min="2" max="32" required value={draft.memory_gib || ''} disabled={pending}
              onChange={e => update({ memory_gib: Number(e.target.value) })} /></Field>
          </div>
          <Field label="最长运行时间（分钟）" hint={expires ? '临时授权至 ' + formatDateTime(expires) : '训练结束或达到时限后自动释放显卡。'}>
            <input type="number" aria-label="最长运行时间（分钟）" value={draft.minutes || ''} min="1" max="1440"
              onChange={e => update({ minutes: Number(e.target.value) })} disabled={pending} required />
          </Field>
        </>}
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} compact /> :
          active ? <Alert><Link to={base + '/' + active.id}>已有任务进行中，查看进度</Link></Alert> :
          blocked ? <Alert><Link to="/storage">个人盘还未就绪，查看状态</Link></Alert> :
          closed ? <Alert>训练资源暂未开放。</Alert> :
          unsupported ? <Alert tone="warning">{unsupported}</Alert> :
          needsGrant && preferred && !selected ? <Alert tone="warning">
            所选授权已不可用。<Link to="/grants">查看其他授权</Link>
          </Alert> :
          needsGrant && selected && !draft.example && (draft.gpu_tier ?? 'standard') === selected.tier
            ? <Alert action={<button className="btn btn-small btn-secondary" type="button" disabled={pending}
                onClick={() => update(fitApproval(draft, selected))}>按获批额度填写</button>}>
              所选授权可用 {selected.cards} 张 GPU，最长 {selected.minutes} 分钟。
            </Alert> :
          needsGrant ? null :
          lowQuota ? <Alert tone="warning">所选配置超出账号额度，请减少核数或内存。</Alert> :
          waiting.length ? <Alert action={<Link to="/workspaces" target="_blank" rel="noopener">管理工作区</Link>}>
            {waiting.join('、')} 额度已占用，提交后将排队等待释放。
          </Alert> : null}
        {startBy && !disabled && <p className="muted small">须在 {formatDateTime(startBy)} 前开始，排队不扣时长。</p>}
        {validation ? <Alert tone="danger">{validation}</Alert> : null}
        {error && !active ? <ErrorState error={error} compact /> : null}
        <div className="task-submit">
          {needsGrant && !active && !closed && !blocked && !unsupported ? <Link className="btn btn-primary" to={trainingRequest(draft.minutes, hardware.count, draft.gpu_tier)}
              target="_blank" rel="noopener noreferrer">
              {hardware.count === 1 ? '申请 GPU' : '申请 ' + hardware.count + ' 张 GPU'}<ArrowUpRight />
            </Link>
            : <button className="btn btn-primary" type="submit" disabled={disabled}>
              {pending ? '提交中…' : approval ? (draft.example ? '用单次授权运行示例' : '用单次授权提交') :
                draft.example ? '提交示例任务' : '提交任务'}
            </button>}
          <button type="button" className="btn btn-ghost" disabled={pending} onClick={() => {
            discard()
            navigate(base)
          }}>取消</button>
        </div>
      </section>
    </form>
    {review && <Modal title="使用这次训练授权？" onClose={() => setReview(null)} footer={
      <>
        <button type="button" className="btn btn-secondary" data-initial-focus onClick={() => setReview(null)}>返回编辑</button>
        {confirmed &&
          <button type="button" className="btn btn-primary" onClick={() => void send(review)}>确认提交</button>}
      </>
    }>
      {confirmed ? <div className="task-approval-summary">
        <strong>{review.project_source === 'example' ? '示例训练' : displayProject(review)}</strong>
        <p>本次使用 {review.gpu_count ?? 1} 张 GPU，最长 {review.minutes} 分钟</p>
        <p>已批准 {confirmed.spec.max_spec[review.gpu_tier === 'premium' ? 'gpu_premium' : 'gpu_standard']} 张 GPU，最长 {formatDuration(confirmed.run_seconds ?? 0)}</p>
        <p>分配到显卡后即用掉这次授权，剩余时间不保留。</p>
      </div> : <p>任务条件已变化，请返回后重新确认。</p>}
    </Modal>}
    {reuse && !!recent.length && <Modal title="复用任务参数" onClose={() => setReuse(false)} footer={
      <button type="button" className="btn btn-secondary" onClick={() => setReuse(false)}>取消</button>
    }>
      <div className="task-recent">
        {recent.map(job => <button type="button" key={job.id} onClick={() => {
          const previous = draftFor(job.spec)
          update(previous.example ? { example: previous.example } : previous)
          setReuse(false)
        }}>
          <span className="task-file"><strong>{displayProject(job.spec)}</strong><span>{showCommand(job.spec)}</span>
            <small>{formatDateTime(job.created_at)} · {job.spec.minutes} 分钟 · {job.spec.gpu_count ?? 1} 张
              {job.spec.launcher === 'torchrun' && ' · DDP'}</small>
          </span>
          <span>填入</span>
        </button>)}
      </div>
    </Modal>}
  </div>
}
