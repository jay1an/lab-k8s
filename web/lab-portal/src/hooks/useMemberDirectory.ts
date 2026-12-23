import { useAsync } from './useAsync'
import { usePortal } from '../portal/PortalProvider'
import { shortId } from '../lib/format'

export function useMemberDirectory() {
  const {api,me} = usePortal()
  const owner = me?.subject.coder_user_id
  const query = useAsync(async ()=>{
    const names = new Map<string,string>()
    if (!api.adminListUsers || !me?.subject.is_admin) return names
    const seen = new Set<string>()
    let cursor:string | undefined
    do {
      const result = await api.adminListUsers({limit:100,cursor})
      for (const {subject:s} of result.items) {
        const display=s.display_name?.trim()
        names.set(s.coder_user_id,display && display!==s.username ? display+' @'+s.username : s.username)
      }
      cursor=result.next_cursor || undefined
      if (cursor && seen.has(cursor)) throw new Error('成员列表分页未前进')
      if (cursor) seen.add(cursor)
    } while (cursor)
    return names
  },[api,owner,me?.subject.is_admin],owner)
  const names=query.error ? null : query.data
  const label = (id?:string) => !id ? '—' : id==='00000000-0000-0000-0000-000000000000' ? '系统' : names?.get(id) ?? shortId(id)
  return {names, label, error:query.error, reload:query.reload}
}
