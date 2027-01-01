import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import { usePendingRequest } from '../hooks/usePendingRequest'
import { formatDuration } from '../lib/format'
import { requestTierView } from '../lib/gpu_display'
import { useTrainingAccess } from '../portal/TrainingAccess'
import type { TrainingDraft } from '../lib/trainingInput'
import { runFields } from '../lib/trainingOffer'
import { poolFor, trainingRequest } from '../lib/trainingCapacity'
import { pollVisible } from '../lib/visibleRefresh'

// Apply and check progress in a separate tab. Returning to this tab refreshes
// both the pending request and (independently) the user's actual grant.
interface Props {
  pinned?: boolean
  draft: TrainingDraft
  update: (patch: Partial<TrainingDraft>) => void
}

export function TrainingRequestAction({ draft, update, pinned }: Props) {
  const { gpu_tier: tier = 'standard', gpu_count: cards = 1, minutes } = draft
  const { profiles } = useTrainingAccess()
  const { data, error, checking, loading, reload } = usePendingRequest(poolFor(tier), 'training')
  useEffect(() => {
    if (!loading) return pollVisible(reload, () => 30_000)
  }, [loading, reload])
  if (checking)
    return (
      <span className="muted small" role="status">
        正在查询申请…
      </span>
    )
  if (error)
    return (
      <>
        <span className="muted small" role="status">
          暂时无法查询申请
        </span>
        <button type="button" className="btn btn-secondary" onClick={reload}>
          重试
        </button>
      </>
    )
  if (data) {
    const request = requestTierView(data)
    const differs = request && (request.count !== cards || data.duration_seconds !== minutes * 60)
    const fill =
      !pinned && differs &&
      runFields(draft, profiles, {
        tier: request.tier,
        cards: request.count,
        minutes: data.duration_seconds / 60,
      })
    return (
      <>
        <span className="muted small task-request" role="status">
          申请待审批{request ? ' · ' + request.count + ' 张 GPU' : ''} · {formatDuration(data.duration_seconds)}
        </span>
        {fill && (
          <button type="button" className="btn btn-primary" onClick={() => update(fill)}>
            按申请填写
          </button>
        )}
        <Link
          className="btn btn-secondary"
          to={'/requests/' + encodeURIComponent(data.id)}
          target="_blank"
          rel="noopener noreferrer"
        >
          查看训练申请
          <ArrowUpRight />
        </Link>
      </>
    )
  }
  return (
    <Link
      className="btn btn-primary"
      aria-busy={loading}
      to={trainingRequest(minutes, cards, tier)}
      target="_blank"
      rel="noopener noreferrer"
    >
      {cards === 1 ? '申请 GPU' : '申请 ' + cards + ' 张 GPU'}
      <ArrowUpRight />
    </Link>
  )
}
