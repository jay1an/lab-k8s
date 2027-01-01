import { useEffect, useState } from 'react'
import { canContinue, continuationDraft } from '../lib/trainingResume'
import { TrainingForm } from '../components/TrainingForm'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { lostTrainingAccess, trainingID } from '../api/training'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from '../hooks/useAsync'
import { draftFor, initialDraft, prefilled } from '../lib/trainingInput'
import { useTrackJob } from '../portal/TrainingProgress'
import { requestedRun } from '../lib/trainingOffer'
import { approvedRun, newTrainingDraft } from '../lib/trainingCapacity'
import { clearTrainingEntry, readTrainingEntry } from '../lib/trainingEntry'
import { EmptyState, ErrorState, Skeleton } from '../components/ui'
import { TrainingRecords } from './TrainingRecords'
import './training.css'

export function TrainingPage({ create = false }: { create?: boolean }) {
  const access = useTrainingAccess()
  const { me } = usePortal()
  const { id } = useParams()
  const location = useLocation()
  // Denial ends this list/detail session. Unmount the complete list so even
  // a slow revalidation cannot flash cached rows or the old search phrase.
  const [missing, markMissing] = useState<string>()
  useEffect(() => {
    if (!id) markMissing(undefined)
  }, [id])
  useEffect(() => {
    if (!access.pending && !access.enabled && !access.error) clearTrainingEntry()
  }, [access.enabled, access.pending, access.error])
  if (access.pending) return <Skeleton />
  if (!access.enabled && access.error) return <ErrorState error={access.error} onRetry={access.retry} />
  if (!access.enabled)
    return <EmptyState title="当前账号未开通 GPU 任务" action={<Link to="/workspaces">我的工作区</Link>} />
  if (create) return <NewTask key={location.key} />
  if (id && (!trainingID.test(id) || id === missing)) return <NotFound />
  return <TrainingRecords key={me?.subject.coder_user_id} detailId={id} onMissing={markMissing} />
}

function NotFound() {
  return <EmptyState title="找不到这次任务" action={<Link to="/training">返回 GPU 任务</Link>} />
}

function NewTask() {
  const { api, me } = usePortal()
  const [query] = useSearchParams()
  const { hash, state } = useLocation()
  const continuing = query.has('resume')
  const from = query.get(continuing ? 'resume' : 'from')
  const { profiles, resume } = useTrainingAccess()
  const returned = query.get('draft')
  const [terminal] = useState(() =>
    returned && !hash && !from && me ? readTrainingEntry(returned, me.subject.username) : null,
  )
  useEffect(() => {
    clearTrainingEntry()
  }, [])
  const previous = useAsync(
    () => (from && trainingID.test(from) ? api.getTrainingJob!(from) : Promise.resolve(null)),
    [api, from],
    from ?? '',
  )
  useTrackJob(null, previous.error, from ?? undefined)
  if (from && previous.loading && !previous.data) return <Skeleton />
  if (from && previous.error && !lostTrainingAccess(previous.error)) {
    return <ErrorState error={previous.error} onRetry={previous.reload} />
  }
  if (from && (!previous.data || previous.data.id !== from || previous.error)) return <NotFound />
  if (continuing) {
    if (!resume || !previous.data || !canContinue(previous.data) || hash ||
      query.getAll('resume').length !== 1 || ['from', 'draft', 'example'].some(k => query.has(k))) {
      return <EmptyState title="这次任务暂时无法续训" action={<Link to="/training">返回 GPU 任务</Link>} />
    }
    return <TrainingForm initial={continuationDraft(previous.data)} source={previous.data} issue="" restoreDraft={false} />
  }
  const blank = !from && !hash && !returned && !query.has('example')
  const preferred = blank && typeof state?.selectedApproval === 'string' ? state.selectedApproval : undefined
  const hint = preferred && me ? approvedRun(me, preferred) : state?.requestedRun
  const offer = blank && me ? requestedRun(me, profiles, hint) : null
  let draft = previous.data
    ? draftFor(previous.data.spec)
    : (terminal ?? offer ?? (me ? newTrainingDraft(me) : initialDraft))
  let issue = returned && !terminal && !from && !hash ? '未能恢复训练参数，请重新打开终端链接或手动填写。' : ''
  if (query.get('example') === 'linear' && !from && !returned && !hash)
    draft = { ...initialDraft, example: 1 }
  if (hash && !from) {
    try {
      draft = prefilled(hash, me!.subject.username)
    } catch {
      issue = '终端传来的参数不完整，请重新填写。'
    }
  }
  return (
    <TrainingForm initial={draft} issue={issue} preferred={preferred} restoreDraft={!from && !returned && !hash} />
  )
}
