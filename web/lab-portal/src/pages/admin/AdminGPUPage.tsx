import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { Alert, Skeleton } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import { useAsync } from '../../hooks/useAsync'
import { useVisiblePoll } from '../../hooks/useVisiblePoll'
import { GPUPageHeader } from './GPUPageHeader'
import { GPUHistoryPage } from './GPUHistoryPage'
import type { GPUCredits } from '../../api/credits'
import { GPUClusterPanel } from './GPUClusterPanel'
import { GPUCreditsPanel } from './GPUCreditsPanel'
import '../overview.css'
import './gpu.css'

function denied(error: unknown) {
  return error instanceof ApiError && (error.status === 401 || error.status === 403)
}

export function AdminGPUPage() {
  const { api, me } = usePortal()
  const [params] = useSearchParams()
  const id = me?.subject.is_admin && me.subject.status === 'active' ? me.subject.coder_user_id : undefined
  const reader = api.gpuCredits
  if (!id || !reader) return <Alert tone="danger" title="无法查看 GPU 用量，请检查管理员权限。" />
  return params.get('view') === 'history' ? (
    <GPUHistoryPage key={id} id={id} reader={reader} />
  ) : (
    <Overview key={id} id={id} reader={reader} />
  )
}

function Overview({ id, reader }: { id: string; reader: GPUCredits }) {
  const [period, setPeriod] = useState<string>()
  const activity = useAsync(() => reader.activity(), [reader], id, {
    clearOnError: true,
  })
  // Preserve the selected scope during a month switch. Until the complete
  // next statement arrives the visible month and rows stay together.
  const monthly = useAsync(() => reader.overview(period), [reader, period], id, { clearOnError: true })
  const blocked = denied(activity.error) || denied(monthly.error)
  useVisiblePoll(activity.reload, blocked ? 0 : 20_000, activity.loading)
  useVisiblePoll(monthly.reload, blocked ? 0 : 60_000, monthly.loading)
  if (blocked) return <Alert tone="danger" title="无法查看 GPU 用量，请检查管理员权限。" />
  const refresh = () => {
    activity.reload()
    monthly.reload()
  }
  return (
    <div className="desk gpu-dashboard">
      <GPUPageHeader
        updated={activity.data?.as_of}
        refresh={refresh}
        loading={activity.loading || monthly.loading}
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
