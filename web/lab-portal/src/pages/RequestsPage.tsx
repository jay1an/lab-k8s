import { usePortal } from '../portal/PortalProvider'
import { ActivityList } from '../components/ActivityList'
import type { AccessRequest, RequestStatus } from '../api/types'
import { copy } from '../i18n/zh'
import { RequestActivity } from '../components/RequestActivity'

const FILTERS: Array<{ label: string; value: RequestStatus | 'ALL' }> = [
  { label: copy.requests.filterAll, value: 'ALL' },
  { label: copy.requests.filterPending, value: 'PENDING' },
  { label: copy.requests.filterApproved, value: 'APPROVED' },
  { label: copy.requests.filterRejected, value: 'REJECTED' },
  { label: copy.requests.filterCancelled, value: 'CANCELLED' },
  { label: copy.requests.filterExpired, value: 'EXPIRED' },
]

export function RequestsPage() {
  const { api, me } = usePortal()
  return (
    <ActivityList<AccessRequest, RequestStatus>
      key={me?.subject.coder_user_id}
      title={copy.requests.title}
      action={copy.requests.new}
      filters={FILTERS}
      group="按状态筛选申请"
      empty="还没有资源申请"
      load={(status, cursor) =>
        api.listMyRequests({ status: status ? [status] : undefined, cursor, limit: 12 })
      }
      matches={(item, status) => item.status === status}
      row={(item) => <RequestActivity item={item} />}
    />
  )
}
