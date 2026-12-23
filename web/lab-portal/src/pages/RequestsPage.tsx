import { Link } from 'react-router-dom'
import { ChevronRight, Cpu, Gpu } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { requestTone } from '../components/tables'
import { Pill } from '../components/ui'
import { ActivityList } from '../components/ActivityList'
import { formatSpec } from '../api/client'
import { requestTierView, tierLabel } from '../lib/gpu_display'
import { formatDateTime, formatDuration, requestStatusLabel } from '../lib/format'
import type { AccessRequest, RequestStatus } from '../api/types'
import { copy } from '../i18n/zh'

const FILTERS: Array<{ label: string; value: RequestStatus | 'ALL' }> = [
  { label: copy.requests.filterAll, value: 'ALL' },
  { label: copy.requests.filterPending, value: 'PENDING' },
  { label: copy.requests.filterApproved, value: 'APPROVED' },
  { label: copy.requests.filterRejected, value: 'REJECTED' },
  { label: copy.requests.filterCancelled, value: 'CANCELLED' },
  { label: copy.requests.filterExpired, value: 'EXPIRED' },
]

function RequestRow({item}: {item: AccessRequest}) {
  const tier = requestTierView(item)
  return <Link to={'/requests/' + item.id} className="activity-row">
    <span className="desk-glyph">{!(item.spec.gpu_standard + item.spec.gpu_premium) ? <Cpu/> : <Gpu/>}</span>
    <div className="activity-main">
      <h2>{tier ? tierLabel(tier) : formatSpec(item.spec)}<span>{formatDuration(item.duration_seconds)}</span></h2>
      {item.reason && <p>{item.reason}</p>}
    </div>
    <time dateTime={item.created_at}>{formatDateTime(item.created_at)}</time>
    <Pill tone={requestTone(item.status)}>{requestStatusLabel(item.status)}</Pill>
    <ChevronRight />
  </Link>
}

export function RequestsPage() {
  const { api, me } = usePortal()
  return <ActivityList<AccessRequest, RequestStatus> key={me?.subject.coder_user_id}
    title={copy.requests.title} action={copy.requests.new} filters={FILTERS} group="按状态筛选申请"
    empty="还没有资源申请"
    load={(status,cursor)=>api.listMyRequests({status:status ? [status] : undefined, cursor, limit:12})}
    matches={(item,status)=>item.status === status}
    row={item=><RequestRow item={item}/>} />
}
