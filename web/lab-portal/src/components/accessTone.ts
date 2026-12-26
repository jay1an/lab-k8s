import type { AccessRequest, Grant } from '../api/types'
import type { Tone } from './ui'

export function requestTone(status: AccessRequest['status']): Tone {
  switch (status) {
    case 'APPROVED':
      return 'success'
    case 'PENDING':
      return 'warning'
    case 'REJECTED':
      return 'danger'
    case 'EXPIRED':
      return 'neutral'
    default:
      return 'neutral'
  }
}

export function grantTone(state: Grant['state']): Tone {
  switch (state) {
    case 'ACTIVE':
      return 'success'
    case 'IN_USE':
    case 'SCHEDULED':
      return 'info'
    case 'EXPIRED':
    case 'EXHAUSTED':
      return 'neutral'
    default:
      return 'danger'
  }
}
