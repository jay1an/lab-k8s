import { Link } from 'react-router-dom'
import { ChartNoAxesCombined, Gauge, RefreshCw } from 'lucide-react'
import { PageHeader } from '../../components/ui'
import { formatTime } from '../../lib/format'

type Props = { history?: boolean; updated?: string; loading: boolean; refresh: () => void }
export function GPUPageHeader({ history = false, updated, loading, refresh }: Props) {
  return (
    <>
      <PageHeader
        title="GPU 用量"
        actions={
          <>
            {updated && <span className="gpu-updated">{formatTime(updated)} 更新</span>}
            <button
              type="button"
              className="btn btn-ghost icon-button"
              onClick={refresh}
              disabled={loading}
              aria-label="刷新"
              title="刷新"
            >
              <RefreshCw />
            </button>
          </>
        }
      />
      <nav className="gpu-tabs" aria-label="GPU 用量视图">
        <Link to="/admin/gpu" aria-current={!history ? 'page' : undefined}>
          <Gauge aria-hidden />
          实况与积分
        </Link>
        <Link to="/admin/gpu?view=history" aria-current={history ? 'page' : undefined}>
          <ChartNoAxesCombined aria-hidden />
          历史趋势
        </Link>
      </nav>
    </>
  )
}
