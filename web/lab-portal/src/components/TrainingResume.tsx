import { ArrowUpRight, FolderOpen, Gpu } from 'lucide-react'
import { Link } from 'react-router-dom'
import { trainingID, trainingStatus, type TrainingJob, type TrainingResume } from '../api/training'
import { useCloudLinks } from '../portal/useCloudLinks'
import { formatBytes, formatDateTime } from '../lib/format'
import { jobGPU } from '../lib/trainingHardware'
import { displayProject, drivePath, showCommand, type TrainingDraft } from '../lib/trainingInput'
import { incompleteCheckpoint, resumeLink } from '../lib/trainingResume'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { CopyButton } from './CopyButton'
import { Field } from './ui'
import './training-resume.css'

type Method = TrainingResume['argument']
const methods: Method[] = ['--resume', '--resume_from_checkpoint', '--resume-from-checkpoint', '--ckpt_path', '--checkpoint', 'env']

export function resumeMethod(method: Method) {
  return method === 'env' ? '环境变量 LAB_RESUME_CHECKPOINT' : method
}

interface Props {
  source: TrainingJob
  draft: TrainingDraft
  update: (change: Partial<TrainingDraft>) => void
  pending: boolean
}

export function ResumeFields({ source, draft, pending, update }: Props) {
  const { spec } = source
  const files = useCloudLinks().jobResults(source.id)
  const options = draft.checkpoint!
  const manual = options.path !== undefined
  const part = incompleteCheckpoint(options.path)
  const change = (patch: Partial<typeof options>) => update({ checkpoint: { ...options, ...patch } })
  return <>
    <div className="resume-heading">
      <h2>原任务</h2>
      {files && <a href={files} target="_blank" rel="noopener noreferrer">
        <FolderOpen aria-hidden />查看原文件<ArrowUpRight aria-hidden />
      </a>}
    </div>
    <div className="resume-source">
      <strong>{displayProject(spec)}</strong>
      <span>{formatDateTime(source.created_at)} · {trainingStatus[source.status]}</span>
      <code>{showCommand(spec)}</code>
      {spec.input && <span>只读数据　<bdi>{drivePath(spec.input_source ?? 'home', spec.input)}</bdi></span>}
    </div>
    {spec.project_source === 'example' ? (
      <div className="resume-recipe">
        <h2>从上次保存的轮次继续</h2>
        <p>读取 <code>outputs/last.ckpt</code>，恢复模型和优化器，再训练 20 轮。</p>
      </div>
    ) : (
      <>
        <div className="resume-checkpoint">
          <h2>训练断点</h2>
          <div className="task-count">
            <div role="group" aria-label="断点选择方式">
              <button type="button" disabled={pending} aria-pressed={!manual}
                onClick={() => change({ path: undefined })}>自动查找</button>
              <button type="button" disabled={pending} aria-pressed={manual}
                onClick={() => { if (!manual) change({ path: '' }) }}>指定路径</button>
            </div>
          </div>
          {manual ? (
            <>
              <Field label="断点路径" hint="从原任务的 project 目录开始填写。">
                <input type="text" aria-label="断点路径" placeholder="outputs/last.ckpt" value={options.path}
                  required autoComplete="off" spellCheck={false} disabled={pending}
                  aria-invalid={!!part} aria-describedby={part ? 'checkpoint-part' : undefined}
                  onChange={event => change({ path: event.target.value })} />
              </Field>
              {part && <div className="resume-part">
                <p role="alert" id="checkpoint-part">{part.message}</p>
                {part.directory && <button type="button" className="btn btn-secondary btn-small"
                  disabled={pending} onClick={() => change({ path: part.directory })}>使用完整目录</button>}
              </div>}
            </>
          ) : (
            <p>只查找原任务新生成的断点，同组取步数最大的一份。</p>
          )}
        </div>
        <Field label="脚本接收方式" hint={options.argument === 'env'
          ? '仅适用于已读取该环境变量并恢复进度的脚本。'
          : '脚本需支持这个参数并加载断点。门户会在原命令末尾加上参数和只读路径。'}>
          <select value={options.argument} disabled={pending} aria-label="脚本接收方式"
            onChange={event => change({ argument: event.target.value as Method })}>
            {methods.map(method => <option value={method} key={method}>{resumeMethod(method)}</option>)}
          </select>
        </Field>
      </>
    )}
    <p className="resume-foot">新结果单独保存，原任务文件保持不变。</p>
  </>
}

export function ResumeHardware({ source, availability }: { source: TrainingJob; availability: string }) {
  const { placement } = source
  return <div className="task-environment">
    <div className="task-env-line"><strong><Gpu aria-hidden />{jobGPU(source)}</strong><span>{availability}</span></div>
    {placement && <div className="task-env-line">
      <span>PyTorch {placement.pytorch} · CUDA {placement.cuda}</span>
      <span>{source.spec.launcher === 'torchrun' ? 'torchrun' : 'Python'}</span>
    </div>}
  </div>
}

export function ResumeOrigin({ job }: { job: TrainingJob }) {
  const { resume } = useTrainingAccess()
  const request = job.spec.resume
  if (!request || !trainingID.test(request.job_id)) return null
  const proof = job.checkpoint
  const retry = resume && job.status === 'failed' && !job.started_at
  return <div className="resume-origin">
    <span>续训自 <Link to={'/training/' + request.job_id}>原任务</Link></span>
    <code>{proof?.path ?? request.path ?? '自动查找'}</code>
    {proof && <span>{formatBytes(proof.bytes)}</span>}
    <span>{resumeMethod(request.argument)}</span>
    {proof && <CopyButton label="复制断点摘要" value={proof.sha256} />}
    {retry && <Link to={resumeLink(request.job_id)}>重新选择断点</Link>}
  </div>
}
