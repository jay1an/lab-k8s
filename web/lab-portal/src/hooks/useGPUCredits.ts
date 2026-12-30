import { useAsync } from './useAsync'
import { usePortal } from '../portal/PortalProvider'
import { useVisiblePoll } from './useVisiblePoll'

export function useGPUCredits(owner?: string, period?: string, cursor?: string) {
  const { api, me } = usePortal()
  const key = [me?.subject.coder_user_id, owner, period, cursor].join('/')
  const query = useAsync(
    async () => (api.gpuCredits && me ? api.gpuCredits.read(owner, period, cursor) : null),
    [api],
    key,
    { clearOnError: true },
  )
  const active = query.data?.items.some((item) => item.state === 'running' || item.state === 'starting')
  useVisiblePoll(query.reload, active ? 60000 : 0, query.loading)
  return query
}
