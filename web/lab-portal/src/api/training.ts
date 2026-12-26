export type TrainingLauncher = 'python' | 'torchrun'
export type TrainingTier = 'standard' | 'premium'

export interface HardwareRequest {
  gpu_count?: number
  gpu_type_id?: string
  gpu_tier?: TrainingTier
  min_gpu_memory_gib?: number
  environment?: string
  launcher?: TrainingLauncher
}

export interface TrainingProfile {
  gpu_type_id: string
  gpu_tier: TrainingTier
  product: string
  nominal_memory_gib: number
  visible_memory_mib: number
  max_cards: number
  compute_capability: string
  environment: string
  image_digest: string
  python: string
  pytorch: string
  cuda: string
  cudnn: string
}

export interface TrainingOption extends TrainingProfile {
  total: number | null
  available: number | null
  max_free_on_node: number | null
  slots?: { cards: number; cpu: number; memory_gib: number }[] | null
}

export interface Placement extends TrainingProfile {
  node: string
  driver: string
  driver_cuda: string
  observed_at: string
  confirmed: boolean
}

export interface TrainingCapabilities {
  examples?: string[]
  profiles?: TrainingOption[]
  launchers?: TrainingLauncher[]
  enabled: boolean
  exchange?: boolean
  gpu_type: string
  gpu_count: number
  max_minutes: number
  max_active: number
}

export interface TrainingSpec extends HardwareRequest {
  project: string
  project_source?: 'exchange' | 'example'
  script: string
  args: string[]
  input?: string
  input_source?: 'exchange'
  requirements?: boolean
  minutes: number
  cpu: number
  memory_gib: number
}

export type TrainingStatus = 'submitted' | 'preparing' | 'queued' | 'starting' | 'running' | 'stopping'
  | 'succeeded' | 'failed' | 'cancelled' | 'timed_out'

export interface TrainingJob {
  id: string
  spec: TrainingSpec
  placement?: Placement
  status: TrainingStatus
  reason?: string
  output: string
  created_at: string
  updated_at: string
  queued_at?: string
  started_at?: string
  finished_at?: string
  deadline?: string
  exit_code?: number
  log_tail?: string
}

export interface TrainingHistory {
  items: TrainingJob[]
  next_cursor?: string | null
}

export function isRunningJob(job: Pick<TrainingJob, 'status'>): boolean {
  return ['submitted', 'preparing', 'queued', 'starting', 'running', 'stopping'].includes(job.status)
}

export const trainingID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

export const trainingStatus: Record<TrainingStatus, string> = {
  submitted: '已提交', preparing: '准备项目', queued: '排队中', starting: '正在启动',
  running: '运行中', stopping: '正在收尾', succeeded: '已完成', failed: '失败',
  cancelled: '已取消', timed_out: '已超时',
}

const reasons: Record<string, string> = {
  waiting_for_quota: '正在等待 CPU、内存或 GPU 额度释放。可以先停止不用的工作区。',
  waiting_for_node: '空闲显卡分散在不同机器上，正在等待同机多卡。排队期间不占卡。',
  waiting_for_inventory: '节点资源信息尚未更新，系统会自动重试，无需重复提交。',
  waiting_for_node_cpu: '有空闲显卡，正在等待同一台机器腾出足够的 CPU。',
  waiting_for_node_memory: '有空闲显卡，正在等待同一台机器腾出足够的内存。',
  waiting_for_node_resources: '有空闲显卡，正在等待一台能同时满足 CPU 和内存要求的机器。',
  gpu_mismatch: '机器上的显卡与任务配置不符，本次未启动训练。请联系管理员核对节点。',
  waiting_for_gpu: '正在等待空闲显卡，暂不占用资源。',
  script_missing: '找不到入口脚本，请检查项目目录和脚本名称。',
  script_empty: '入口脚本没有可运行的内容。请确认文件已保存并上传完整，再重新提交。',
  script_syntax: '入口脚本有语法错误。请根据日志中的行号修正后重新提交。',
  script_check_failed: '入口脚本太大或过于复杂，无法检查。请将数据和代码分开放置。',
  directory_missing: '找不到目录，请检查项目和数据分别选在哪个盘、路径是否正确。',
  bad_path: '请使用普通目录，去掉路径里的特殊字符。',
  unsafe_file: '项目中有链接、密钥或特殊文件。请只保留训练所需的普通文件。',
  project_too_large: '项目副本过大。再次运行时，将存放大文件的文件夹选为只读数据目录。',
  project_changed: '排队时项目副本发生了变化，请重新提交。',
  requirements_missing: '没有找到 requirements.txt，请补上文件或关闭依赖安装。',
  bad_requirements: '请在 requirements.txt 中每行填写一个包名，可带版本范围，例如 numpy>=2,<3。',
  incompatible_base: '依赖与内置 PyTorch 或 CUDA 版本冲突，请移除重复的框架依赖。',
  dependency_failed: '依赖安装失败，请根据日志检查包名和版本。',
  storage_full: '个人盘空间不足。请腾出空间后重新提交。',
  output_exists: '任务目录已存在。为保护已有文件，本次没有覆盖它。',
  storage_error: '读写文件失败，请检查项目目录后重试。',
  prepare_error: '项目准备失败，请查看日志。',
  script_error: '训练脚本异常退出，具体错误见日志。',
  oom: '内存不足，请减小批量大小或提高任务内存。',
  job_lost: '训练任务意外中止，请确认已保存的输出。',
  pod_lost: '训练进程意外中止，请确认已保存的输出。',
  pod_failed: '训练容器未正常完成，请查看日志。',
  schedule_failed: '训练节点暂时不可用，请稍后重新提交。',
  deadline: '已到运行时限或授权截止时间。',
  queue_timeout: '等待超过 24 小时，请重新提交。',
  user_cancelled: '你取消了这次任务。',
  access_changed: '账号、存储或资源授权发生变化，任务已停止。',
  grant_ending: '剩余授权时间不足，请先申请 GPU。',
}

export function trainingReason(job: TrainingJob): string {
  if (job.reason && Object.hasOwn(reasons, job.reason)) return reasons[job.reason]
  return job.status === 'failed' ? '任务未能完成，请检查输出和运行日志。' : ''
}
