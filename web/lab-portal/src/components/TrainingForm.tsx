import { useEffect, useState } from 'react'
import type { Me } from '../api/types'
import { useTrainingSubmission } from '../hooks/useTrainingSubmission'
import { ChevronLeft, History } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { incompleteCheckpoint } from '../lib/trainingResume'
import { ResumeFields, ResumeHardware } from './TrainingResume'
import { isRunningJob, type TrainingJob } from '../api/training'
import { useAsync } from '../hooks/useAsync'
import { useCloudLinks } from '../portal/useCloudLinks'
import { useStorageAccess } from '../portal/StorageAccess'
import { useVisibleMeRefresh } from '../hooks/useVisibleMeRefresh'
import { useVisiblePoll } from '../hooks/useVisiblePoll'
import { usePortal } from '../portal/PortalProvider'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { CreditEstimate } from './CreditEstimate'
import { useTaskDraft } from '../portal/TaskDraft'
import { useTrackJob } from '../portal/TrainingProgress'
import { distributedCommand } from '../lib/trainingInput'
import type { TrainingDraft } from '../lib/trainingInput'
import { fitsPair, pairMinimum, runFields } from '../lib/trainingOffer'
import { approvedRun, poolFor, trainingCapacity } from '../lib/trainingCapacity'
import { pairBudget, hardwareSelection } from '../lib/trainingHardware'
import { TrainingRequestAction } from './TrainingRequestAction'
import { TrainingHardware } from './TrainingHardware'
import { ReviewRun, ReuseRun } from './TrainingDialogs'
import { formatDateTime } from '../lib/format'
import { Alert, ErrorState, Field, PageHeader } from './ui'
import { ExampleResources, TrainingExample } from './TrainingExample'
import { TrainingFiles } from './TrainingFiles'

const base = '/training'

interface Props {
  initial: TrainingDraft
  issue: string
  restoreDraft: boolean
  source?: TrainingJob
  preferred?: string
}

export function TrainingForm(props: Props) {
  const { me } = usePortal()
  return me ? <ReadyTrainingForm {...props} me={me} /> : null
}

function ReadyTrainingForm({ me, initial, issue, restoreDraft, source, preferred }: Props & { me: Me }) {
  const { api } = usePortal()
  const navigate = useNavigate()
  const editor = useTaskDraft(initial, restoreDraft, source?.id)
  const recipe = source?.spec.project_source === 'example'
  const back = source ? base + '/' + source.id : base
  const { draft, pending, change, discard } = editor
  useVisibleMeRefresh(20_000)
  const list = useAsync(
    () => api.listTrainingJobs!({ limit: 12 }),
    [api, me.subject.coder_user_id],
    me.subject.coder_user_id,
  )
  const storage = useStorageAccess()
  const { access } = storage
  const training = useTrainingAccess()
  const hardware = hardwareSelection(training, draft)
  const exchange = training.exchange && !!access?.exchange_bytes
  const cloud = useCloudLinks(exchange)
  useVisiblePoll(training.retry, training.profiles ? 15_000 : 0, training.pending)
  useEffect(() => {
    if (training.profiles) training.retry()
  }, [training.retry, !!training.profiles])
  const missingExchange =
    !exchange && (draft.projectBase === 'exchange' || (draft.inputBase === 'exchange' && !!draft.input.trim()))
  const missingLibrary = (draft.inputBase === 'datasets' || draft.inputBase === 'models') &&
    !!draft.input.trim() && !access?.[draft.inputBase]
  const unavailable = missingExchange || missingLibrary
  const [reuse, setReuse] = useState(false)
  const recent = list.error ? [] : (list.data?.items.filter((job) => !isRunningJob(job)) ?? [])
  const active = list.data?.items.find(isRunningJob)
  useTrackJob(active ?? list.data?.items[0], list.error)
  useVisiblePoll(list.reload, active ? 4000 : 30000, list.loading)
  const username = me.subject.username
  const { needsGrant, lowQuota, waiting, expires, startBy, approval } = trainingCapacity(me, draft, preferred)
  const selected = approvedRun(me, preferred)
  const fit = runFields(draft, training.profiles, selected)
  const pairOverLimit = hardware.distributed && lowQuota
  const blocked = me.home.status !== 'READY' || !me.home.quota.configured
  const closed = ['cpu', poolFor(draft.gpu_tier)].some((pool) => !me.pools.find((p) => p.id === pool)?.open)
  const unsupported =
    (source && (!training.resume || training.error) ? '无法确认当前续训权限，请刷新后重试。' : '') ||
    (draft.example && !training.linear ? '示例暂不可用，请切换到自己的项目。' : '') ||
    hardware.unavailable ||
    (/^\s*torchrun(?:\s|$)/.test(draft.command) ? '请填写脚本和参数，在训练资源中选择张数和启动方式。' : '')
  const disabled =
    !!incompleteCheckpoint(draft.checkpoint?.path) ||
    !!unsupported ||
    unavailable ||
    !!draft.previousInput ||
    pending ||
    !!active ||
    !list.data ||
    !!list.error ||
    needsGrant ||
    blocked ||
    closed ||
    lowQuota
  const submission = useTrainingSubmission({
    source,
    me,
    editor,
    hardware,
    preferred,
    disabled,
    issue,
    reload: list.reload,
  })

  const { submit, error, validation, clearError } = submission

  function update(patch: Partial<TrainingDraft>) {
    const launcher =
      hardware.ddp && !patch.example && patch.command ? distributedCommand(patch.command) : undefined
    const next = launcher ? { ...patch, ...launcher, node_count: launcher.node_count } : patch
    // Buttons, pasted torchrun commands and approval shortcuts enter
    // through the same path. Individual edits must remain editable.
    change(next.node_count === 2 && next.gpu_count && draft.node_count !== 2
      ? { ...next, ...pairBudget(draft, next.gpu_count, me.usage.limits.memory_bytes) }
      : next)
    clearError()
  }

  function submitLabel() {
    if (pending) return '提交中…'
    if (source) return approval ? '用单次授权续训' : '提交续训任务'
    if (draft.example) return approval ? '用单次授权运行示例' : '提交示例任务'
    return approval ? '用单次授权提交' : '提交任务'
  }

  function guidance() {
    if (list.error) return <ErrorState error={list.error} onRetry={list.reload} compact />
    if (active)
      return (
        <Alert>
          <Link to={base + '/' + active.id}>已有任务进行中，查看进度</Link>
        </Alert>
      )
    if (blocked)
      return (
        <Alert>
          <Link to="/storage">个人盘还未就绪，查看状态</Link>
        </Alert>
      )
    if (closed) return <Alert>训练资源暂未开放。</Alert>
    if (unsupported) return <Alert tone="warning">{unsupported}</Alert>
    if (pairOverLimit) return <Alert tone="warning">{fitsPair(me)
      ? '所选配置超出账号额度，请减少 CPU 或内存。'
      : pairMinimum + '可改用单机，或联系管理员调整额度。'}</Alert>
    if (needsGrant) {
      if (preferred && !selected)
        return (
          <Alert tone="warning">
            所选授权已不可用。<Link to="/grants">查看其他授权</Link>
          </Alert>
        )
      if (!selected || !fit || source) return null
      return (
        <Alert
          action={
            <button
              type="button"
              className="btn btn-small btn-secondary"
              disabled={pending}
              onClick={() => update(fit)}
            >
              按获批额度填写
            </button>
          }
        >
          所选授权可用 {selected.cards} 张 GPU，最长 {selected.minutes} 分钟。
        </Alert>
      )
    }
    if (lowQuota) return <Alert tone="warning">所选配置超出账号额度，请减少核数或内存。</Alert>
    if (!waiting.length) return null
    return (
      <Alert
        action={
          <Link to="/workspaces" target="_blank" rel="noopener">
            管理工作区
          </Link>
        }
      >
        {waiting.join('、')} 额度已占用，提交后将排队等待释放。
      </Alert>
    )
  }

  return (
    <div className="tasks">
      <Link className="task-back" to={back}>
        <ChevronLeft />
        {source ? '原任务' : 'GPU 任务'}
      </Link>
      <PageHeader title={source ? '继续训练' : '新建 GPU 任务'} />
      <form className="task-compose" onSubmit={submit}>
        <section className="task-sheet task-form">
          {source ? (
            <ResumeFields source={source} draft={draft} update={update} pending={pending} />
          ) : (
            <>
              <div className="task-form-heading">
                <h2>{draft.example ? '运行示例' : '运行项目'}</h2>
                {(training.linear || draft.example) && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-small"
                    disabled={pending}
                    onClick={() => update({ example: draft.example ? undefined : 1 })}
                  >
                    {draft.example ? '返回我的项目' : '试用示例'}
                  </button>
                )}
                {!draft.example && !!recent.length && (
                  <button
                    className="btn btn-ghost btn-small"
                    type="button"
                    disabled={pending}
                    onClick={() => setReuse(true)}
                  >
                    <History />
                    复用参数
                  </button>
                )}
              </div>
              {draft.example ? (
                <TrainingExample
                  cards={draft.example}
                  selection={hardware}
                  pending={pending}
                  change={(example) => update({ example })}
                />
              ) : (
                <>
                  <TrainingFiles
                    draft={draft}
                    update={update}
                    pending={pending}
                    exchange={exchange}
                    cloudExchange={!!cloud.exchange}
                    projects={!!cloud.projects}
                    datasets={!!access?.datasets}
                    models={!!access?.models}
                    owner={me.subject.coder_user_id}
                    user={username}
                  />
                  {unavailable && (
                    <Alert
                      tone="warning"
                      action={
                        storage.error ? (
                          <button type="button" className="btn btn-small btn-secondary" onClick={storage.retry}>
                            重试
                          </button>
                        ) : null
                      }
                    >
                      {storage.loading
                        ? '正在确认网盘权限…'
                        : missingLibrary ? '没有确认该公共目录的权限，请重新选择数据来源。'
                        : '暂时无法使用“我的实验文件”。请检查网盘连接或改用个人盘。'}
                    </Alert>
                  )}
                  {(access?.datasets || access?.models) && (
                    <div className="task-public">
                      <span>公共只读目录</span>
                      {access.datasets && <code>/datasets</code>}
                      {access.models && <code>/models</code>}
                    </div>
                  )}
                </>
              )}
            </>
          )}
          {source && unavailable && (
            <Alert tone="warning">{storage.loading ? '正在核对存储权限…' : '原任务的项目或数据目录不可用，请检查存储权限。'}</Alert>
          )}
        </section>
        <section className="task-sheet task-form">
          <h2>训练资源</h2>
          {draft.example || recipe ? (
            <ExampleResources selection={hardware} stale={!!training.error} />
          ) : (
            <>
              {source ? <ResumeHardware source={source} availability={hardware.capacity.text} /> : (
                <TrainingHardware
                  draft={draft}
                  update={update}
                  pending={pending}
                  selection={hardware}
                  stale={!!training.error}
                />
              )}
              <div className="task-fields">
                <Field label={hardware.distributed ? "CPU 总计（核）" : "CPU（核）"}>
                  <input
                    type="number"
                    min={hardware.distributed ? 2 : 1}
                    step={hardware.distributed ? 2 : 1}
                    max="8"
                    required
                    value={draft.cpu || ''}
                    disabled={pending}
                    onChange={(e) => update({ cpu: Number(e.target.value) })}
                  />
                </Field>
                <Field label={hardware.distributed ? "内存总计（GiB）" : "内存（GiB）"}>
                  <input
                    type="number"
                    min={hardware.distributed ? 4 : 2}
                    step={hardware.distributed ? 2 : 1}
                    max="32"
                    required
                    value={draft.memory_gib || ''}
                    disabled={pending}
                    onChange={(e) => update({ memory_gib: Number(e.target.value) })}
                  />
                </Field>
              </div>
              {hardware.distributed && <span className="muted small">{draft.cpu >= 2 && draft.memory_gib >= 4 && !(draft.cpu % 2 || draft.memory_gib % 2)
                ? '每台分配 ' + draft.cpu / 2 + ' 核 CPU · ' + draft.memory_gib / 2 + ' GiB 内存'
                : '请填写能在两台机器之间均分的总量'}</span>}
              <Field
                label="最长运行时间（分钟）"
                hint={expires ? '临时授权至 ' + formatDateTime(expires) : '训练结束或达到时限后自动释放显卡。'}
              >
                <input
                  type="number"
                  aria-label="最长运行时间（分钟）"
                  value={draft.minutes || ''}
                  min="1"
                  max="1440"
                  onChange={(e) => update({ minutes: Number(e.target.value) })}
                  disabled={pending}
                  required
                />
              </Field>
            </>
          )}
          {!unsupported && !training.error && (
            <CreditEstimate models={hardware.compatible.map(p => p.gpu_type_id)} count={hardware.count} minutes={draft.minutes}/>
          )}
          {guidance()}
          {startBy && !disabled && (
            <p className="muted small">须在 {formatDateTime(startBy)} 前开始，排队不扣时长。</p>
          )}
          {validation ? <Alert tone="danger">{validation}</Alert> : null}
          {error && !active ? <ErrorState error={error} compact /> : null}
          <div className="task-submit">
            {needsGrant && !pairOverLimit && !active && !closed && !blocked && !unsupported ? (
              <TrainingRequestAction draft={draft} update={update} pinned={!!source} />
            ) : (
              <button className="btn btn-primary" type="submit" disabled={disabled}>
                {submitLabel()}
              </button>
            )}
            <button
              type="button"
              className="btn btn-ghost"
              disabled={pending}
              onClick={() => {
                discard()
                navigate(back)
              }}
            >
              取消
            </button>
          </div>
        </section>
      </form>
      <ReviewRun {...submission} />
      {reuse && !!recent.length && <ReuseRun recent={recent} update={update} close={() => setReuse(false)} />}
    </div>
  )
}
