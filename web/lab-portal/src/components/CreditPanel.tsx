import { useState } from 'react'
import { ChevronRight } from 'lucide-react'
import { useGPUCredits } from '../hooks/useGPUCredits'
import { balance, points } from '../lib/gpuCredits'
import { usePortal } from '../portal/PortalProvider'
import { CreditHistory } from './CreditHistory'
import './credits.css'

export function CreditPanel({
  owner,
  username,
  allowAddition,
}: {
  owner?: string
  username?: string
  allowAddition?: boolean
}) {
  const { api } = usePortal()
  const { data, loading, error, reload } = useGPUCredits(owner)
  const [opened, setOpened] = useState(false)
  if (!api.gpuCredits || (!data && !error)) return null
  const total = data ? data.monthly_credits + data.extra_credits : 0
  const width = (seconds: number) => Math.min(100, (100 * seconds) / Math.max(1, total * 3600)) + '%'
  return (
    <section className="desk-panel credit-panel" aria-label="GPU 模拟积分">
      <header>
        <h2>
          GPU 积分 <span>模拟</span>
        </h2>
        {data && (
          <button type="button" className="btn btn-ghost btn-small" onClick={() => setOpened(true)}>
            用量明细
            <ChevronRight aria-hidden />
          </button>
        )}
      </header>
      {data ? (
        <>
          <div className="credit-balance">
            <strong>{balance(data)}</strong>
            <span>本月共 {total} 分</span>
          </div>
          <div className="credit-meter" aria-hidden>
            <span style={{ width: width(data.used_point_seconds) }} />
            <span style={{ width: width(data.held_point_seconds) }} />
          </div>
          <div className="credit-caption">
            <span>已用 {points(data.used_point_seconds)}</span>
            {data.held_point_seconds > 0 && <span>预留 {points(data.held_point_seconds)}</span>}
            <span>不影响用卡</span>
          </div>
        </>
      ) : (
        <div className="credit-caption">
          <span>用量暂不可用</span>
          <button className="btn btn-ghost btn-small" type="button" disabled={loading} onClick={reload}>
            重试
          </button>
        </div>
      )}
      {opened && (
        <CreditHistory
          key={owner}
          owner={owner}
          username={username}
          allowAddition={allowAddition}
          close={() => setOpened(false)}
        />
      )}
    </section>
  )
}
