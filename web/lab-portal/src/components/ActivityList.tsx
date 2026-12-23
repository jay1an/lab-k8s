import { useEffect, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Plus, RefreshCw } from 'lucide-react'
import { usePage } from './PageControls'
import { usePortal } from '../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Skeleton } from './ui'
import '../pages/overview.css'
import '../pages/activity.css'

type Entry = { id: string; subject_id: string }
type Page<T> = { items: T[]; next_cursor?: string | null }

export function useActivityRefresh(reload: () => void) {
  useEffect(() => {
    const refresh = () => { if (document.visibilityState === 'visible') reload() }
    const timer = window.setInterval(refresh, 60_000)
    document.addEventListener('visibilitychange',refresh)
    return () => { clearInterval(timer);document.removeEventListener('visibilitychange',refresh) }
  },[reload])
}

export function ActivityList<T extends Entry, S extends string>({
  title, action, filters, group, empty, load, matches, row,
}: {
  title: string
  action: string
  filters: { label: string; value: S | 'ALL' }[]
  group: string
  empty: string
  load: (state: S | undefined, cursor?: string) => Promise<Page<T>>
  matches: (entry: T, state: S) => boolean
  row: (entry: T) => ReactNode
}) {
  const { me } = usePortal()
  const [params,setParams] = useSearchParams()
  const selected = filters.find(f => f.value === params.get('status')) ?? filters[0]
  const filter = selected.value
  const owner = me?.subject.coder_user_id
  const query = usePage<T>({title,filter}, async cursor => {
    const page = await load(filter === 'ALL' ? undefined : filter, cursor)
    if (!owner || page.items.some(item => item.subject_id !== owner)) throw new Error('记录与当前用户不匹配')
    return page
  })
  const {page,reload} = query
  const items = page?.items.filter(item => filter === 'ALL' || matches(item, filter))
  useActivityRefresh(reload)
  return <div className="desk activity">
    <PageHeader title={title} actions={<>
      <button className="btn btn-ghost icon-button" type="button" aria-label="刷新" onClick={reload} disabled={query.loading}><RefreshCw /></button>
      <Link className="btn btn-primary" to="/requests/new"><Plus />{action}</Link>
    </>} />
    <div className="activity-tabs" role="group" aria-label={group}>
      {filters.map(({label,value}) => <button type="button" key={value} aria-pressed={value===filter}
        onClick={()=>{setParams(value === 'ALL' ? {} : {status:value},{replace:true})}}>{label}</button>)}
    </div>
    {query.error ? <ErrorState error={query.error} onRetry={reload}/> : null}
    {!page && query.loading && <Skeleton lines={4} />}
    {items && <section className="desk-panel activity-list" aria-label={title}>
      {items.length ? items.map(item => <article key={item.id}>{row(item)}</article>) :
        <EmptyState title={filter === 'ALL' ? empty : '暂无' + selected.label + '记录'} />}
    </section>}
    {query.pager}
  </div>
}
