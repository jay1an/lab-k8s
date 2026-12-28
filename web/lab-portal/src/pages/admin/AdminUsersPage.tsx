import { hasReadyHome } from '../../lib/homeDisk'
import { gpuLabel } from '../../api/studentServices'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, RefreshCw, Search, UserRoundPlus } from 'lucide-react'
import { StudentServices, serviceStatus } from './StudentServices'
import { MemberDialog, plans, roles } from './MemberDialog'
import { MemberNameButton, MemberNameDialog } from './MemberName'
import { useMembers } from './useMembers'
import { usePage } from '../../components/PageControls'
import { usePortal } from '../../portal/PortalProvider'
import { Alert, EmptyState, ErrorState, PageHeader, Pill, Skeleton } from '../../components/ui'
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
  const members = useMembers(reload)
  const services = members.data?.services
  const plansById = new Map(services?.students.map(plan=>[plan.id, plan]))
  const plansByOwner = new Map(services?.students.filter(plan=>plan.coder_user_id).map(plan=>[plan.coder_user_id, plan]))
  // The member tier is based on permanent workspace cards, even before
  // the first sign-in. A job-only allowance keeps the basic tier.
  const waiting = members.data?.items.filter(item=>item.stage !== 'linked'
    && (item.stage === 'incomplete' || !page?.items.some(row=>row.subject.username===item.username))
    && (!tier || tier === (plansById.get(item.request_id)?.settings.gpus ? 'gpu' : 'basic'))
    && (!status || (item.stage === 'waiting' && status === (plansById.get(item.request_id)?.retirement ? 'suspended':'active')))
    && [item.username,item.display_name].some(value=>value.toLowerCase().includes(search.toLowerCase()))) ?? []

  return <div className="desk manage">
    <PageHeader title={labels.usersTitle} actions={<>
      <button type="button" className="btn btn-ghost icon-button" aria-label="刷新" disabled={loading} onClick={members.refresh}><RefreshCw /></button>
      {members.data && <button type="button" className="btn btn-primary" onClick={()=>members.open('new')}>
        <UserRoundPlus aria-hidden="true" />新建账号
      </button>}
    </>}/>
    {members.notice && <Alert tone="success">{members.notice}</Alert>}
    {members.error ? <Alert tone="warning" action={<button className="btn btn-ghost" onClick={members.refresh}>重试</button>}>新账号列表暂时不可用</Alert> : null}
    {members.dialogProps && <MemberDialog {...members.dialogProps}/>}
    {members.nameProps && <MemberNameDialog {...members.nameProps}/>}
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
        <option value="gpu">GPU 工作区成员</option>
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
    {waiting.length > 0 && <section className="desk-panel member-waiting" aria-label="新账号">
      <header><h2>新账号</h2></header>
      {waiting.map(item=>{
        const setup = plansById.get(item.request_id)
        return <div key={item.request_id}>
        <span>
          <span className="member-name">
            <b>{item.display_name || item.username}</b>
            {!setup?.retirement && <MemberNameButton member={item} open={members.editName} disabled={!!error}/>}
          </span>
          <small>{[item.display_name && '@'+item.username, roles[item.role], item.profile!=='none' && plans[item.profile],
            setup?.compute && !setup.retirement && gpuLabel(setup.settings)].filter(Boolean).join(' · ')}</small>
        </span>
        <Pill tone={item.stage==='waiting'?'neutral':'warning'}>
          {setup && (setup.retirement || setup.issue) ? serviceStatus(setup) : item.stage==='waiting'?'待进入门户':'创建未完成'}
        </Pill>
        <div className="waiting-actions">
          {setup && services && <StudentServices compact plan={setup} services={services} refresh={members.refresh}/>}
          {!setup?.retirement && <button type="button" className="btn btn-secondary btn-small" onClick={()=>members.open(item)}>
            {item.stage==='waiting'?'重置密码':'继续创建'}
          </button>}
        </div>
      </div>})}
    </section>}
    {page && (page.items.length>0 || waiting.length===0) && <section className="desk-panel manage-members" aria-label={labels.members}>
      {page.items.length ? <>
        <div className="member-grid member-head" aria-hidden="true">
          <span>成员</span><span>计算额度</span><span>个人盘</span><span>账号状态</span>
        </div>
        {page.items.map(({subject:s,limits,home})=>{
          const name = s.display_name?.trim() || s.username
          const ready = hasReadyHome(home)
          const pending = s.status === 'active' && s.tier === 'basic' && !s.is_admin && home.status === 'NOT_CONFIGURED'
          const teacherOnly = pending && s.academic_role === 'teacher'
          const role = s.academic_role && roles[s.academic_role]
          const actual = home.quota?.hard_limit_bytes
          const count = (value:number|null|undefined,suffix:string) => value == null ? '未配置' : value + suffix
          const plan = plansByOwner.get(s.coder_user_id)
          const graduated = plan?.stage === 'graduated'
          const gpu = plan ? (!plan.compute ? '未开通计算' : gpuLabel(plan.settings)) : count(limits.gpu_standard,' 张标准 GPU')
          const premium = limits.gpu_premium ? ' · '+limits.gpu_premium+' 张高级 GPU' : ''
          return <Link key={s.coder_user_id} className="member-grid member-row" to={'/admin/users/'+s.coder_user_id}>
            <span className="member-name">
              <span aria-hidden="true" className="avatar">{Array.from(name)[0]?.toUpperCase()}</span>
              <span><b>{name}</b><small>{[name!==s.username && '@'+s.username, role, !teacherOnly && !plan?.retirement && tierLabel(s.tier),(s.is_admin || (s.coder_user_id===me?.subject.coder_user_id && me.subject.is_admin)) && '管理员'].filter(Boolean).join(' · ')}</small></span>
            </span>
            {graduated ? <span className="member-quota">资料已保留</span> : teacherOnly || (plan && !plan.compute) ? <span className="member-quota">未开通计算</span> :
              <span className="member-quota">{formatCpuLimit(limits.cpu_millicores)} · {formatLimit(limits.memory_bytes)}
                <small>{gpu}{premium} · {count(limits.max_workspaces,' 个工作区')}</small></span>}
            <span className="member-disk">
              <span className="mobile-key">个人盘　</span>
              {graduated ? (actual != null ? formatLimit(actual)+' · 已保留' : '—') :
                teacherOnly || (plan && !plan.compute) ? '未开通' : pending ? <span className="member-pending">待开通</span> : <>
                {ready && actual != null ? formatLimit(actual) : homeStatusLabel(home.status)}
                <small>{ready && actual === limits.home_bytes ? '已就绪' : '目标 ' + formatLimit(limits.home_bytes)}</small>
              </>}
            </span>
            <Pill tone={graduated ? 'neutral' : plan?.issue ? 'warning' : s.status==='active'?'success':'danger'}>
              {graduated ? '已毕业' : plan?.issue ? '待处理' : plan?.retirement ? '停用中' : s.status==='active' ? labels.active : labels.suspended}
            </Pill>
            <ChevronRight aria-hidden="true" />
          </Link>
        })}
      </> : <EmptyState title={filtered?'没有匹配的成员':labels.noUsers} action={filtered &&
        <button className="btn btn-secondary" onClick={()=>{setSearch('');setQuery('');setTier('');setStatus('')}}>清空筛选</button>} />}
    </section>}
    {pager}
  </div>
}
