import { useEffect, useRef } from 'react'
import { ChevronLeft } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { useTrainingJob } from '../hooks/useTrainingJob'
import { canOrganizeOutput, hasTrainingOutput, isRunningJob, trainingReason } from '../api/training'
import type { TrainingJob } from '../api/training'
import { usePortal } from '../portal/PortalProvider'
import { displayProject, drivePath, showCommand } from '../lib/trainingInput'
import { TaskBell } from '../components/TaskAlerts'
import { trainingCapacity } from '../lib/trainingCapacity'
import { jobGPU } from '../lib/trainingHardware'
import { formatDateTime } from '../lib/format'
import { Alert, ErrorState, Modal, PageHeader, Skeleton } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { TrainingOutput } from '../components/TrainingOutput'
import { OccupiedWorkspaces } from '../components/OccupiedWorkspaces'
import { duration, elapsed, TrainingStatus } from '../components/TrainingStatus'

function Logs({ job }: { job: TrainingJob }) {
  const box = useRef<HTMLPreElement>(null)
  const follow = useRef(true)
  useEffect(() => {
    if (box.current && follow.current) box.current.scrollTop = box.current.scrollHeight
  }, [job.log_tail])
  return (
    <section className="task-log" aria-label="运行日志">
      <div>
        <h2>运行日志</h2>
        {job.log_tail ? <CopyButton value={job.log_tail} label="复制日志" /> : null}
      </div>
      <pre
        tabIndex={0}
        ref={box}
        onScroll={(e) => {
          const el = e.currentTarget
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
        }}
      >
        {job.log_tail || (isRunningJob(job) ? '等待输出…' : '本次任务没有可显示的输出。')}
      </pre>
    </section>
  )
}

export function TrainingDetail({ id, onMissing }: { id: string; onMissing: (id: string) => void }) {
  const { me, releasing } = usePortal()
  const filesFirst = useLocation().hash === '#files'
  const { item, job, denied, active, canCancel, confirm, open, close, cancel, error, saving } = useTrainingJob(id)
  useEffect(() => {
    if (denied) onMissing(id)
  }, [denied, onMissing, id])
  if (denied) return null
  if (!job)
    return item.error ? (
      <>
        <Link className="task-back" to="/training">
          <ChevronLeft />
          返回 GPU 任务
        </Link>
        <ErrorState error={item.error} onRetry={item.reload} />
      </>
    ) : (
      <Skeleton />
    )
  const explanation = trainingReason(job)
  const output = hasTrainingOutput(job) && !item.error
    ? <TrainingOutput key={id} id={id} finished={canOrganizeOutput(job)} initialOrganize={filesFirst} />
    : null
  const spec = job.spec
  const quotaBlocked = active && job.reason === 'waiting_for_quota' && !item.error
  const missing = quotaBlocked && me ? trainingCapacity(me, spec).waiting : []
  return (
    <div className="tasks">
      <Link className="task-back" to="/training">
        <ChevronLeft />
        GPU 任务
      </Link>
      <PageHeader
        title={displayProject(spec)}
        actions={
          <>
            <span aria-live="polite">
              <TrainingStatus job={job} />
            </span>
            {canCancel && <TaskBell id={id} />}
            {active ? (
              <button className="btn btn-secondary" type="button" disabled={!canCancel} onClick={open}>
                取消任务
              </button>
            ) : (
              <Link className="btn btn-primary" to={'/training/new?from=' + id}>
                再次运行
              </Link>
            )}
          </>
        }
      />
      {item.error ? <ErrorState error={item.error} onRetry={item.reload} compact /> : null}
      {quotaBlocked ? (
        <>
          <Alert
            action={
              <Link to="/workspaces" target="_blank" rel="noopener noreferrer">
                管理工作区
              </Link>
            }
          >
            {releasing?.length
              ? '正在核对额度…'
              : missing.length
                ? '正在等待 ' + missing.join('、') + ' 额度，释放后自动继续。'
                : '正在等待可用额度，释放后自动继续。'}
          </Alert>
          {!!missing.length && <OccupiedWorkspaces gpuOnly={missing.length === 1 && missing[0] === 'GPU'} />}
        </>
      ) : explanation ? (
        <Alert tone={job.status === 'failed' ? 'danger' : 'info'}>{explanation}</Alert>
      ) : null}
      {filesFirst && output}
      <TrainingInfo job={job} />
      <Logs job={job} />
      {!filesFirst && output}
      {confirm ? (
        <Modal
          title="取消这次 GPU 任务？"
          onClose={close}
          footer={
            <>
              <button className="btn btn-secondary" type="button" disabled={saving} onClick={close}>
                继续运行
              </button>
              <button className="btn btn-danger" type="button" disabled={saving} onClick={cancel}>
                {saving ? '正在取消…' : '确认取消'}
              </button>
            </>
          }
        >
          <p>{displayProject(spec)} 将停止执行，已写入个人盘的文件会保留。</p>
          {error ? <ErrorState error={error} compact /> : null}
        </Modal>
      ) : null}
    </div>
  )
}

function TrainingInfo({ job }: { job: TrainingJob }) {
  const spec = job.spec
  const command = showCommand(spec)
  return (
    <section className="task-sheet task-info">
      <div className="task-command">
        <code>{command}</code>
        <CopyButton label="复制命令" value={command} />
      </div>
      <dl>
        <div>
          <dt>显卡</dt>
          <dd>{jobGPU(job)}</dd>
        </div>
        <div>
          <dt>启动方式</dt>
          <dd>{spec.launcher === 'torchrun' ? 'torchrun · DDP' : 'Python'}</dd>
        </div>
        {job.placement && (
          <div>
            <dt>{job.placement.confirmed && (!job.placement.peer || job.placement.peer.confirmed) ? '运行节点' : '计划节点'}</dt>
            <dd>{[job.placement.node, job.placement.peer?.node].filter(Boolean).join(' · ')}</dd>
          </div>
        )}
        <div>
          <dt>资源</dt>
          <dd>
            {spec.cpu} 核 · {spec.memory_gib} GiB
          </dd>
        </div>
        <div>
          <dt>提交时间</dt>
          <dd>{formatDateTime(job.created_at)}</dd>
        </div>
        {job.status === 'queued' && job.queued_at ? (
          <div>
            <dt>已排队</dt>
            <dd>{elapsed(job.queued_at)}</dd>
          </div>
        ) : (
          <div>
            <dt>运行时长</dt>
            <dd>{duration(job)}</dd>
          </div>
        )}
        {job.deadline ? (
          <div>
            <dt>最晚结束</dt>
            <dd>{formatDateTime(job.deadline)}</dd>
          </div>
        ) : null}
        {spec.input ? (
          <div>
            <dt>只读输入</dt>
            <dd>
              {drivePath(spec.input_source ?? 'home', spec.input)}
            </dd>
          </div>
        ) : null}
        {job.exit_code !== undefined ? (
          <div>
            <dt>退出码</dt>
            <dd>{job.exit_code}</dd>
          </div>
        ) : null}
      </dl>
      {job.placement && (
        <div className="task-runtime" aria-label="训练环境">
          <strong>PyTorch {job.placement.pytorch}</strong>
          <span>CUDA {job.placement.cuda}</span>
          <span>cuDNN {job.placement.cudnn}</span>
          <span>Python {job.placement.python}</span>
          <span>驱动 {job.placement.driver}</span>
          <span>算力 {job.placement.compute_capability}</span>
          <CopyButton label="复制镜像摘要" value={job.placement.image_digest} />
        </div>
      )}
    </section>
  )
}
