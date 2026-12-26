import { Link } from 'react-router-dom'
import { ChevronRight, Cpu, Gpu } from 'lucide-react'
import { requestTone } from './accessTone'
import { Pill } from './ui'
import { formatSpec } from '../api/client'
import { requestTierView, tierLabel } from '../lib/gpu_display'
import { formatDateTime, formatDuration, requestStatusLabel } from '../lib/format'
import type { AccessRequest } from '../api/types'

export function RequestActivity({ item }: { item: AccessRequest }) {
  const tier = requestTierView(item)
  return (
    <Link to={'/requests/' + item.id} className="activity-row">
      <span className="desk-glyph">
        {!(item.spec.gpu_standard + item.spec.gpu_premium) ? <Cpu /> : <Gpu />}
      </span>
      <div className="activity-main">
        <h2>
          {tier ? tierLabel(tier) : formatSpec(item.spec)}
          <span>{formatDuration(item.duration_seconds)}</span>
        </h2>
        {item.reason && <p>{item.reason}</p>}
      </div>
      <time dateTime={item.created_at}>{formatDateTime(item.created_at)}</time>
      <Pill tone={requestTone(item.status)}>{requestStatusLabel(item.status)}</Pill>
      <ChevronRight />
    </Link>
  )
}
