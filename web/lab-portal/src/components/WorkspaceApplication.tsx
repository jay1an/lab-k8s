import type { MouseEventHandler } from 'react'
import { Link } from 'react-router-dom'
import { usePendingRequest } from '../hooks/usePendingRequest'
import type { WorkspacePool } from '../lib/workspace_catalog'
import { Alert } from './ui'

interface Props {
  pool: WorkspacePool
  title: string
  expired?: boolean
  onLeave: MouseEventHandler<HTMLAnchorElement>
}

/** Only mounted when the student actually needs approval. */
export function WorkspaceApplication({ pool, title, expired, onLeave }: Props) {
  const { data, loading, error, reload } = usePendingRequest(pool)
  const style = 'btn btn-small btn-secondary'
  if (loading) return <Alert title="正在查询申请…" />
  if (error) return <Alert tone="warning" title="暂时无法查询申请"
    action={<button type="button" className={style} onClick={reload}>重试</button>} />
  if (data) return <Alert title="申请已提交，等待审批"
    action={<Link className={style} onClick={onLeave} to={'/requests/' + encodeURIComponent(data.id)}>查看申请</Link>} />

  return <Alert tone="warning" title={title}
    action={<Link className={style} onClick={onLeave} to={'/requests/new?pool=' + pool}>
      {expired ? '重新申请' : '申请'}
    </Link>} />
}
