import { useEffect } from 'react'
import { ChevronLeft } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { useTrainingJob } from '../hooks/useTrainingJob'
import { hasFinishedFiles, hasTrainingOutput, trainingReason } from '../api/training'
import type { TrainingJob } from '../api/training'
import { usePortal } from '../portal/PortalProvider'
import { displayProject, drivePath, showCommand } from '../lib/trainingInput'
import { TaskBell } from '../components/TaskAlerts'
import { trainingCapacity } from '../lib/trainingCapacity'
import { jobGPU, launchMethod } from '../lib/trainingHardware'
import { formatDateTime } from '../lib/format'
import { Alert, ErrorState, Modal, PageHeader, Skeleton } from '../components/ui'
import { CopyButton } from '../components/CopyButton'
import { canContinue, resumeLink } from '../lib/trainingResume'
import { ResumeOrigin } from '../components/TrainingResume'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { TrainingOutput } from '../components/TrainingOutput'
import { OccupiedWorkspaces } from '../components/OccupiedWorkspaces'
import { duration, TrainingStatus } from '../components/TrainingStatus'
import { TrainingQueue } from '../components/TrainingQueue'
import { TrainingLogs } from '../components/TrainingLogs'

export function TrainingDetail({ id, onMissing }: { id: string; onMissing: (id: string) => void }) {
  const { resume } = useTrainingAccess()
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
  const explanation = job.status === 'queued' ? '' : trainingReason(job)
  const output = (hasTrainingOutput(job) || hasFinishedFiles(job)) && !item.error
    ? <TrainingOutput key={id} id={id} distributed={job.spec.node_count === 2} finished={hasFinishedFiles(job)} fileState={job.file_state} initialOrganize={filesFirst} />
    : null
  const spec = job.spec
  const continuation = resume && !item.error && canContinue(job)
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
              <>
                <Link className={continuation ? 'btn btn-secondary' : 'btn btn-primary'} to={'/training/new?from=' + id}>
                  再次运行
                </Link>
                {continuation && <Link className="btn btn-primary" to={resumeLink(id)}>继续训练</Link>}
              </>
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
      <TrainingQueue job={job} stale={!!item.error} />
      {filesFirst && output}
      <TrainingInfo job={job} />
      {(job.status !== 'queued' || job.log_tail) && <TrainingLogs key={'logs-' + id} job={job} />}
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
        <CopyButton label={spec.resume || spec.node_count === 2 ? '复制基础命令' : '复制命令'} value={command} />
      </div>
      {spec.resume && <ResumeOrigin job={job} />}
      <dl>
        <div>
          <dt>显卡</dt>
          <dd>{jobGPU(job)}</dd>
        </div>
        <div>
          <dt>启动方式</dt>
          <dd>{launchMethod(spec)}</dd>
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
        {job.status !== 'queued' && (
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
