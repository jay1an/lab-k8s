import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useAsync } from '../hooks/useAsync'
import { usePortal } from '../portal/PortalProvider'
import '../pages/activity.css'

interface Page<T> { items: T[]; next_cursor?: string | null }

export function usePage<T>(filter:object, read:(cursor?:string)=>Promise<Page<T>>) {
  const { api, me } = usePortal()
  const [saved,setSaved] = useState({key:'',cursors:[] as string[]})
  const key = JSON.stringify([me?.subject.coder_user_id,filter])
  const cursors = saved.key === key ? saved.cursors : []
  useEffect(() => {
    setSaved(prev => prev.key === key || !prev.cursors.length ? prev : {key,cursors:[]})
  },[key])
  const cursor = cursors.at(-1)
  const scope = JSON.stringify([key,cursor])
  const result = useAsync(async () => ({scope,page:await read(cursor)}),[api,scope],scope)
  const page = result.data?.scope === scope && !result.error ? result.data.page : undefined
  const next = page?.next_cursor
  const canAdvance = !!next && !cursors.includes(next)
  return {
    page, error:result.error, loading:result.loading, reload:result.reload,
    pager:(cursors.length > 0 || canAdvance) && <div className="activity-pager">
      <button className="btn btn-small btn-ghost" type="button" disabled={!cursors.length || result.loading}
        onClick={()=>setSaved({key,cursors:cursors.slice(0,-1)})}><ChevronLeft />上一页</button>
      <span aria-live="polite">第 {cursors.length+1} 页</span>
      <button className="btn btn-small btn-ghost" type="button" disabled={!canAdvance || result.loading}
        onClick={()=>next && setSaved({key,cursors:[...cursors,next]})}>下一页<ChevronRight /></button>
    </div>,
  }
}
