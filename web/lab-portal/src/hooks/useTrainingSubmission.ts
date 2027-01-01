import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import type { Me } from '../api/types'
import { trainingID, type TrainingJob, type TrainingSpec } from '../api/training'
import { refreshPortalData } from '../lib/refresh'
import { trainingCapacity } from '../lib/trainingCapacity'
import { environmentLabel, type hardwareSelection } from '../lib/trainingHardware'
import { checkpointError, continueSpec } from '../lib/trainingResume'
import { trainingSpec } from '../lib/trainingInput'
import { usePortal } from '../portal/PortalProvider'
import type { useTaskDraft } from '../portal/TaskDraft'
import { useTrainingProgress } from '../portal/TrainingProgress'

interface Options {
  source?: TrainingJob
  me: Me
  editor: ReturnType<typeof useTaskDraft>
  hardware: ReturnType<typeof hardwareSelection>
  preferred?: string
  disabled: boolean
  issue: string
  reload: () => void
}

interface Proposal {
  spec: TrainingSpec
  budget?: { cards: number; seconds: number; startBy: string; environment?: string }
}

const changed = '任务条件已变化，请重新确认。'

// Recompute the request at click time. In particular a grant can expire
// between account refreshes, or a project picker can finish during review.
function proposal({ source, me, disabled, hardware, preferred, editor: { draft } }: Options): Proposal {
  if (disabled) throw Error(changed)
  if (hardware.issue) throw Error(hardware.issue)
  const spec = source ? continueSpec(source, draft) : trainingSpec({ ...draft, ...hardware.request }, me.subject.username)
  const { approval, needsGrant, lowQuota } = trainingCapacity(me, draft, preferred)
  if (needsGrant || lowQuota || (approval && source?.spec.training_grant_id === approval.id)) throw Error(changed)
  if (!approval) return { spec }
  const max = approval.spec.max_spec
  return {
    spec: { ...spec, training_grant_id: approval.id },
    budget: {
      cards: spec.gpu_tier === 'premium' ? max.gpu_premium : max.gpu_standard,
      seconds: approval.run_seconds ?? 0,
      startBy: approval.valid_until,
      environment: hardware.sample && environmentLabel(hardware.sample),
    },
  }
}

function matches(review: Proposal, options: Options) {
  try {
    // Both values are built locally in wire order, without UI or queue state.
    return JSON.stringify(review) === JSON.stringify(proposal(options))
  } catch {
    return false
  }
}

export function useTrainingSubmission(options: Options) {
  const { editor, reload, disabled } = options
  const { api } = usePortal()
  const { observe } = useTrainingProgress()
  const navigate = useNavigate()
  const [review, setReview] = useState<Proposal | null>(null)
  const [validation, setValidation] = useState(editor.resumed ? '' : options.issue)
  const [error, setError] = useState<unknown>(null)
  const lock = useRef(false)
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])

  function clearError() {
    setValidation('')
    setError(null)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (lock.current || disabled || review) return
    clearError()
    try {
      const next = proposal(options)
      if (next.budget) setReview(next)
      else void send(next.spec)
    } catch (cause) {
      setValidation(cause instanceof Error ? cause.message : '请检查任务参数。')
    }
  }

  function confirm() {
    if (!review || lock.current) return
    if (!matches(review, options)) {
      setReview(null)
      setValidation(changed)
      refreshPortalData()
      return
    }
    void send(review.spec)
  }

  async function send(spec: TrainingSpec) {
    lock.current = true
    setReview(null)
    let key = ''
    try {
      key = editor.start(JSON.stringify(spec))
      const job = await api.submitTraining!(spec, key)
      if (!job || !trainingID.test(job.id)) throw Error()
      editor.finish(key, true)
      observe(job)
      if (live.current) navigate('/training/' + job.id, { replace: true })
      refreshPortalData()
    } catch (cause) {
      if (key) editor.finish(key, false)
      if (live.current) {
        const message = checkpointError(cause)
        if (message) setValidation(message)
        else setError(cause)
        reload()
      }
    } finally {
      lock.current = false
    }
  }

  return {
    submit,
    error,
    validation,
    clearError,
    review,
    confirmed: review && matches(review, options) ? review.budget : null,
    confirm,
    dismiss: () => setReview(null),
  }
}
