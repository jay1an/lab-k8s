import type { MouseEventHandler } from 'react'
import { Link } from 'react-router-dom'
import { usePendingRequest } from '../hooks/usePendingRequest'
import type { WorkspacePool } from '../lib/workspace_catalog'
import { Alert } from './ui'

type Props = {
  pool: WorkspacePool
  onLeave: MouseEventHandler<HTMLAnchorElement>
} & ({ primaryLabel: string } | { title: string; expired?: boolean })

/** Both the main action and a notice follow the same pending request. */
export function WorkspaceApplication(props: Props) {
  const { pool, onLeave } = props
  const { data, loading, error, reload } = usePendingRequest(pool)
  const secondary = 'btn btn-small btn-secondary'
  if (loading) return <Alert title="正在查询申请…" />
  if (error)
    return (
      <Alert
        tone="warning"
        title="暂时无法查询申请"
        action={
          <button type="button" className={secondary} onClick={reload}>
            重试
          </button>
        }
      />
    )

  const pending = '申请已提交，等待审批'
  const primary = 'primaryLabel' in props
  const to = data ? '/requests/' + encodeURIComponent(data.id) : '/requests/new?pool=' + pool
  const label = primary ? props.primaryLabel : props.expired ? '重新申请' : '申请'
  const action = (
    <Link className={primary ? 'btn btn-primary' : secondary} onClick={onLeave} to={to}>
      {data ? '查看申请' : label}
    </Link>
  )
  if (primary)
    return (
      <>
        {data && <span role="status">{pending}</span>}
        {action}
      </>
    )
  return data ? (
    <Alert title={pending} action={action} />
  ) : (
    <Alert tone="warning" title={props.title} action={action} />
  )
}
