import type { TrainingJob } from '../api/training'
import type { useTrainingSubmission } from '../hooks/useTrainingSubmission'
import { formatDateTime, formatDuration } from '../lib/format'
import { displayProject, draftFor, drivePath, showCommand, type TrainingDraft } from '../lib/trainingInput'
import { launchMethod } from '../lib/trainingHardware'
import { resumeMethod } from './TrainingResume'
import { Modal } from './ui'

type Submission = Pick<ReturnType<typeof useTrainingSubmission>, 'review' | 'confirmed' | 'confirm' | 'dismiss'>

export function ReviewRun({ review, confirmed, confirm, dismiss }: Submission) {
  if (!review) return null
  return (
    <Modal
      title="使用这次训练授权？"
      onClose={dismiss}
      footer={
        <>
          <button type="button" className="btn btn-secondary" data-initial-focus onClick={dismiss}>
            返回编辑
          </button>
          {confirmed && (
            <button type="button" className="btn btn-primary" onClick={confirm}>
              确认提交
            </button>
          )}
        </>
      }
    >
      {confirmed ? (
        <div className="task-approval-summary">
          <strong>{review.spec.project_source === 'example' ? '示例训练' : displayProject(review.spec)}</strong>
          <div className="task-review-command">
            <code>{showCommand(review.spec)}</code>
            {review.spec.resume && <span>续训断点　<bdi>{review.spec.resume.path || '自动查找'}</bdi> · {resumeMethod(review.spec.resume.argument)}</span>}
            {review.spec.input && <span>只读数据　<bdi>{drivePath(review.spec.input_source ?? 'home', review.spec.input)}</bdi></span>}
            {confirmed.environment && <span>{confirmed.environment}</span>}
          </div>
          <p>
            本次使用 {review.spec.gpu_count ?? 1} 张 GPU，最长 {review.spec.minutes} 分钟
          </p>
          <p>
            已批准 {confirmed.cards} 张 GPU，最长 {formatDuration(confirmed.seconds)}
          </p>
          <p>分配到显卡后即用掉这次授权，剩余时间不保留。</p>
        </div>
      ) : (
        <p>任务条件已变化，请返回后重新确认。</p>
      )}
    </Modal>
  )
}

interface ReuseProps {
  recent: TrainingJob[]
  update: (patch: Partial<TrainingDraft>) => void
  close: () => void
}

export function ReuseRun({ recent, update, close }: ReuseProps) {
  return (
    <Modal
      title="复用任务参数"
      onClose={close}
      footer={
        <button type="button" className="btn btn-secondary" onClick={close}>
          取消
        </button>
      }
    >
      <div className="task-recent">
        {recent.map((job) => (
          <button
            type="button"
            key={job.id}
            onClick={() => {
              const previous = draftFor(job.spec)
              // A historical job replaces the project and its input together.
              // An example, however, must leave the personal draft intact.
              update(previous.example ? { example: previous.example } : {
                ...previous, singleFile: !!previous.singleFile, entryBound: true,
                previousInput: undefined, previousCommand: undefined,
              })
              close()
            }}
          >
            <span className="task-file">
              <strong>{displayProject(job.spec)}</strong>
              <span>{showCommand(job.spec)}</span>
              <small>
                {formatDateTime(job.created_at)} · {job.spec.minutes} 分钟 · {job.spec.gpu_count ?? 1} 张
                {job.spec.launcher === 'torchrun' && ' · ' + launchMethod(job.spec)}
              </small>
            </span>
            <span>填入</span>
          </button>
        ))}
      </div>
    </Modal>
  )
}
