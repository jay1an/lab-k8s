import { useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { ApiError } from '../../api/client'
import { Alert, PageHeader, Skeleton } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import { useAsync } from '../../hooks/useAsync'
import { useVisiblePoll } from '../../hooks/useVisiblePoll'
import { formatTime } from '../../lib/format'
import { GPUClusterPanel } from './GPUClusterPanel'
import { GPUCreditsPanel } from './GPUCreditsPanel'
import '../overview.css'
import './gpu.css'

function denied(error: unknown) {
  return error instanceof ApiError && (error.status === 401 || error.status === 403)
}

export function AdminGPUPage() {
  const { api, me } = usePortal()
  const [period, setPeriod] = useState<string>()
  const id = me?.subject.is_admin && me.subject.status === 'active' ? me.subject.coder_user_id : undefined
  const reader = api.gpuCredits
  const activity = useAsync(async () => (id && reader ? reader.activity() : null), [reader], id, {
    clearOnError: true,
  })
  // Preserve the selected scope during a month switch. Until the complete
  // next statement arrives the visible month and rows stay together.
  const monthly = useAsync(
    async () => (id && reader ? reader.overview(period) : null),
    [reader, period],
    id,
    { clearOnError: true },
  )
  const blocked = !id || !reader || denied(activity.error) || denied(monthly.error)
  useVisiblePoll(activity.reload, blocked ? 0 : 20_000, activity.loading)
  useVisiblePoll(monthly.reload, blocked ? 0 : 60_000, monthly.loading)
  if (blocked) return <Alert tone="danger" title="无法查看 GPU 用量，请检查管理员权限。" />
  const refresh = () => {
    activity.reload()
    monthly.reload()
  }
  return (
    <div className="desk gpu-dashboard">
      <PageHeader
        title="GPU 用量"
        actions={
          <>
            {activity.data && <span className="gpu-updated">{formatTime(activity.data.as_of)} 更新</span>}
            <button
              type="button"
              className="btn btn-ghost icon-button"
              onClick={refresh}
              disabled={activity.loading || monthly.loading}
              aria-label="刷新"
              title="刷新"
            >
              <RefreshCw />
            </button>
          </>
        }
      />
      <div className="desk-col">
        {activity.error ? (
          <Alert
            tone="warning"
            title="无法读取集群实况"
            action={
              <button className="btn btn-ghost" type="button" onClick={activity.reload}>
                重试
              </button>
            }
          />
        ) : activity.data ? (
          <GPUClusterPanel activity={activity.data} />
        ) : (
          <Skeleton lines={4} />
        )}
        {monthly.error ? (
          <Alert
            tone="warning"
            title="无法读取月度积分"
            action={
              <>
                {period && (
                  <button className="btn btn-ghost" type="button" onClick={() => setPeriod(undefined)}>
                    回到本月
                  </button>
                )}
                <button className="btn btn-ghost" type="button" onClick={monthly.reload}>
                  重试
                </button>
              </>
            }
          />
        ) : monthly.data ? (
          <GPUCreditsPanel statement={monthly.data} change={setPeriod} loading={monthly.loading} />
        ) : (
          <Skeleton lines={5} />
        )}
      </div>
    </div>
  )
}
