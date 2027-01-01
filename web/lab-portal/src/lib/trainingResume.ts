import { hasFinishedFiles, trainingID, type TrainingJob, type TrainingSpec } from '../api/training'
import { ApiError } from '../api/transport'
import { draftFor, exchangePath, showScript, type TrainingDraft } from './trainingInput'

export function resumeLink(id: string) {
  return '/training/new?resume=' + id
}

export function canContinue(job: TrainingJob) {
  return job.can_resume === true && !job.file_state && hasFinishedFiles(job) && !!job.placement?.confirmed &&
    (job.spec.node_count !== 2 || job.placement.peer?.confirmed === true)
}

// Keep the original argv verbatim. Editing CPU, RAM or time must not parse
// shell text, re-resolve the GPU model, or bring back a previous grant.
export function continuationDraft(job: TrainingJob): TrainingDraft {
  const { spec, placement } = job
  return {
    ...draftFor(spec), example: undefined,
    command: showScript(spec), project: spec.project,
    cpu: spec.cpu, memory_gib: spec.memory_gib, minutes: spec.minutes,
    gpu_count: spec.gpu_count ?? 1, node_count: spec.node_count,
    gpu_tier: spec.gpu_tier, gpu_type_id: placement?.gpu_type_id,
    environment: placement?.environment, launcher: spec.launcher,
    checkpoint: { argument: spec.resume?.argument ?? (spec.args?.includes('--') ? 'env' : '--resume') },
  }
}

const stepDirectory = /^checkpoint-[0-9]{1,18}$/
const shardFile = /-[0-9]+-of-[0-9]+\.(?:pt|pth|ckpt|safetensors|bin|pth\.tar)$/i
const trainerFile = /^(?:(?:pytorch_model|model|adapter_model)\.(?:bin|safetensors)|(?:optimizer|scheduler|scaler)\.pt|rng_state(?:_[0-9]+)?\.pth)$/i

// A distributed checkpoint is mounted as a single directory. Offer the
// parent only when it is itself a valid checkpoint selection.
export function incompleteCheckpoint(path?: string) {
  if (!path) return
  const parts = path.split('/')
  const name = parts.pop()!
  const trainer = stepDirectory.test(parts.at(-1) ?? '')
  if (!shardFile.test(name) && !(trainer && trainerFile.test(name))) return
  const directory = parts.join('/')
  return {
    message: '这是断点的一部分，请选择完整的断点目录。',
    directory: trainer && validCheckpoint(directory) ? directory : undefined,
  }
}

function validCheckpoint(path: string) {
  const parts = path.split('/')
  return exchangePath(path) && parts.length <= 10 &&
    parts.every(s => !/^(?:labRuns$|(?:credentials|secrets?|kubeconfig)(?:\.|$))/i.test(s)) &&
    (/\.(?:pt|pth|ckpt|safetensors|bin|pth\.tar|fsdp\.zip)$/i.test(path) || stepDirectory.test(parts.at(-1)!))
}

export function continueSpec(source: TrainingJob, draft: TrainingDraft): TrainingSpec {
  const { checkpoint, cpu, memory_gib, minutes } = draft
  if (!canContinue(source) || !trainingID.test(source.id) || !checkpoint) throw Error('请重新选择原任务。')
  const { path, argument } = checkpoint
  const part = incompleteCheckpoint(path)
  if (part) throw Error(part.message)
  if (path !== undefined && !validCheckpoint(path)) {
    throw Error('请填写原任务项目内的断点路径，例如 outputs/last.ckpt 或 checkpoints/checkpoint-100。')
  }
  const { training_grant_id: _previous, ...spec } = source.spec
  if (spec.args?.some(arg => /^(?:--resume(?:[-_]from[-_]checkpoint)?|--ckpt_path|--checkpoint)(?:=|$)/.test(arg) ||
      (arg === '--' && argument !== 'env'))) {
    throw Error('原命令已有断点参数或参数结束符，请用“再次运行”调整命令。')
  }
  return {
    ...spec, gpu_type_id: source.placement!.gpu_type_id, environment: source.placement!.environment,
    minutes, cpu, memory_gib, resume: { job_id: source.id, argument, ...(path ? { path } : {}) },
  }
}

export function checkpointError(error: unknown) {
  if (!(error instanceof ApiError)) return ''
  switch (error.details?.reason) {
    case 'training_resume_invalid': return '请检查断点路径和脚本接收方式。'
    case 'training_resume_unavailable': return '原任务、训练环境或存储授权已变更，请重新选择历史任务。'
    case 'training_resume_mismatch': return '原任务的代码、数据或硬件配置不匹配，请重新选择历史任务。'
    default: return ''
  }
}
