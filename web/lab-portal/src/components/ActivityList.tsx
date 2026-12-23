import { useEffect, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Plus, RefreshCw } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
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
  const { api, me } = usePortal()
  const [params,setParams] = useSearchParams()
  const selected = filters.find(f => f.value === params.get('status')) ?? filters[0]
  const filter = selected.value
  const [history,setHistory] = useState<string[]>([])
  const cursor = history.at(-1)
  const owner = me?.subject.coder_user_id
  const key = JSON.stringify([owner, filter, cursor])
  const query = useAsync(async () => {
    const page = await load(filter === 'ALL' ? undefined : filter, cursor)
    if (!owner || page.items.some(item => item.subject_id !== owner)) throw new Error('记录与当前用户不匹配')
    return { ...page, key }
  }, [api, key], key)
  // Avoid showing a previous account, filter or page while a request resolves.
  const page = !query.error && query.data?.key === key ? query.data : undefined
  const items = page?.items.filter(item => filter === 'ALL' || matches(item, filter))
  const next = page?.next_cursor
  const { reload } = query
  useActivityRefresh(reload)
  return <div className="desk activity">
    <PageHeader title={title} actions={<>
      <button className="btn btn-ghost icon-button" type="button" aria-label="刷新" onClick={reload} disabled={query.loading}><RefreshCw /></button>
      <Link className="btn btn-primary" to="/requests/new"><Plus />{action}</Link>
    </>} />
    <div className="activity-tabs" role="group" aria-label={group}>
      {filters.map(({label,value}) => <button type="button" key={value} aria-pressed={value===filter}
        onClick={()=>{setHistory([]);setParams(value === 'ALL' ? {} : {status:value},{replace:true})}}>{label}</button>)}
    </div>
    {query.error ? <ErrorState error={query.error} onRetry={reload}/> : null}
    {!page && query.loading && <Skeleton lines={4} />}
    {items && <section className="desk-panel activity-list" aria-label={title}>
      {items.length ? items.map(item => <article key={item.id}>{row(item)}</article>) :
        <EmptyState title={filter === 'ALL' ? empty : '暂无' + selected.label + '记录'} />}
    </section>}
    {(history.length > 0 || next) && <div className="activity-pager">
      <button className="btn btn-small btn-ghost" type="button" disabled={!history.length || query.loading}
        onClick={()=>setHistory(old=>old.slice(0,-1))}><ChevronLeft />上一页</button>
      <span>第 {history.length+1} 页</span>
      <button className="btn btn-small btn-ghost" type="button" disabled={!next || history.includes(next) || query.loading}
        onClick={()=>next && setHistory(old=>[...old,next])}>下一页<ChevronRight /></button>
    </div>}
  </div>
}
