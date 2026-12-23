import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, RefreshCw, Search } from 'lucide-react'
import { usePage } from '../../components/PageControls'
import { usePortal } from '../../portal/PortalProvider'
import { EmptyState, ErrorState, PageHeader, Pill, Skeleton } from '../../components/ui'
import { formatCpuLimit, formatLimit, homeStatusLabel, tierLabel } from '../../lib/format'
import type { AccountStatus, Tier } from '../../api/types'
import { copy } from '../../i18n/zh'
import '../overview.css'
import './admin.css'

const labels=copy.admin

export function AdminUsersPage() {
  const { api, me } = usePortal()
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState('')
  const [tier, setTier] = useState<Tier | ''>('')
  const [status, setStatus] = useState<AccountStatus | ''>('')
  const params = {q:search || undefined, tier:tier || undefined, status:status || undefined}
  const {page, loading, error, reload, pager} = usePage(params,cursor=>api.adminListUsers({...params, cursor, limit:20}))
  const filtered = !!(search || tier || status)

  return <div className="desk manage">
    <PageHeader title={labels.usersTitle} actions={
      <button type="button" className="btn btn-ghost icon-button" aria-label="刷新" disabled={loading} onClick={reload}><RefreshCw /></button>
    }/>
    <form className="manage-search" onSubmit={event=>{
      event.preventDefault()
      if (query.trim() === search) reload()
      else setSearch(query.trim())
    }}>
      <div>
        <input type="search" value={query} onChange={event=>{
          setQuery(event.target.value)
          if (!event.target.value) setSearch('')
        }} placeholder="搜索姓名或用户名" aria-label="搜索姓名或用户名"/>
        <button type="submit" className="btn btn-secondary"><Search />{copy.common.search}</button>
      </div>
      <select value={tier} onChange={event=>setTier(event.target.value as Tier | '')} aria-label="按等级筛选">
        <option value="">{labels.allTiers}</option>
        <option value="basic">基础成员</option>
        <option value="gpu">GPU 成员</option>
        <option value="advanced">全池成员</option>
      </select>
      <select value={status} onChange={event=>setStatus(event.target.value as AccountStatus | '')} aria-label="按账号状态筛选">
        <option value="">全部状态</option>
        <option value="active">{labels.active}</option>
        <option value="suspended">{labels.suspended}</option>
      </select>
    </form>
    {loading && !page && <Skeleton lines={5} />}
    {error ? <ErrorState error={error} onRetry={reload} /> : null}
    {page && <section className="desk-panel manage-members" aria-label={labels.members}>
      {page.items.length ? <>
        <div className="member-grid member-head" aria-hidden="true">
          <span>成员</span><span>计算额度</span><span>个人盘</span><span>账号状态</span>
        </div>
        {page.items.map(({subject:s,limits,home})=>{
          const name = s.display_name?.trim() || s.username
          const ready = home.status === 'READY'
          const pending = s.status === 'active' && s.tier === 'basic' && !s.is_admin && home.status === 'NOT_CONFIGURED'
          const actual = home.quota?.hard_limit_bytes
          const count = (value:number|null|undefined,suffix:string) => value == null ? '未配置' : value + suffix
          const gpu = count(limits.gpu_standard,' 张标准 GPU')
          const premium = limits.gpu_premium ? ' · '+limits.gpu_premium+' 张高级 GPU' : ''
          return <Link key={s.coder_user_id} className="member-grid member-row" to={'/admin/users/'+s.coder_user_id}>
            <span className="member-name">
              <span aria-hidden="true" className="avatar">{Array.from(name)[0]?.toUpperCase()}</span>
              <span><b>{name}</b><small>{[name!==s.username && '@'+s.username, tierLabel(s.tier),(s.is_admin || (s.coder_user_id===me?.subject.coder_user_id && me.subject.is_admin)) && '管理员'].filter(Boolean).join(' · ')}</small></span>
            </span>
            <span className="member-quota">{formatCpuLimit(limits.cpu_millicores)} · {formatLimit(limits.memory_bytes)}
              <small>{gpu}{premium} · {count(limits.max_workspaces,' 个工作区')}</small></span>
            <span className="member-disk">
              <span className="mobile-key">个人盘　</span>
              {pending ? <span className="member-pending">待开通</span> : <>
                {ready && actual != null ? formatLimit(actual) : homeStatusLabel(home.status)}
                <small>{ready && actual === limits.home_bytes ? '已就绪' : '目标 ' + formatLimit(limits.home_bytes)}</small>
              </>}
            </span>
            <Pill tone={s.status==='active'?'success':'danger'}>{s.status==='active' ? labels.active : labels.suspended}</Pill>
            <ChevronRight aria-hidden="true" />
          </Link>
        })}
      </> : <EmptyState title={filtered?'没有匹配的成员':labels.noUsers} action={filtered &&
        <button className="btn btn-secondary" onClick={()=>{setSearch('');setQuery('');setTier('');setStatus('')}}>清空筛选</button>} />}
    </section>}
    {pager}
  </div>
}
