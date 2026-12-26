import { textLimit } from '../../lib/applications'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ChevronLeft, RefreshCw } from 'lucide-react'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { HomeCard } from '../../components/HomeCard'
import { CopyButton } from '../../components/CopyButton'
import { Alert, ErrorState, Field, Modal, Pill, Skeleton } from '../../components/ui'
import { formatCpu, formatBytes, formatLimit, tierLabel } from '../../lib/format'
import { memberPatch, memberSettings, quotaFields, type MemberSettings } from '../../lib/memberBudget'
import type { AdminUser, Tier } from '../../api/types'
import { copy } from '../../i18n/zh'
import { ApiError } from '../../api/client'
import { refreshPortalData } from '../../lib/refresh'
import { StudentSetupPanel } from './StudentSetupPanel'
import { activityLabel, type StudentService } from '../../api/studentServices'
import { StudentServices } from './StudentServices'
import { MemberDialog, roles } from './MemberDialog'
import { MemberNameButton, MemberNameDialog } from './MemberName'
import { useMembers } from './useMembers'
import '../overview.css'
import '../setup.css'
import './admin.css'

const labels = copy.admin

export function AdminUserPage() {
  const { userId = '' } = useParams<{ userId: string }>()
  const { me } = usePortal()
  return <Member key={JSON.stringify([me?.subject.coder_user_id,userId])} userId={userId} />
}

function Member({ userId }: {userId:string}) {
  const { api } = usePortal()
  const state = useAsync(async () => {
    const item = await api.adminGetUser(userId)
    if (item.subject.coder_user_id !== userId) throw new Error('加载成员失败')
    return item
  }, [api,userId])
  const [update, setUpdate] = useState<{source:AdminUser; response:AdminUser}>()
  // Display the confirmed server response while the subsequent GET is in flight.
  const user = update && state.data === update.source ? update.response : state.data
  const { reload } = state
  const members = useMembers(reload)
  const account = members.data?.items.find(item=>item.stage === 'linked' && item.coder_user_id === userId
    && item.username === user?.subject.username)
  const role = user?.subject.academic_role
  const services = members.data?.services
  const student = services?.students.find(plan=>plan.coder_user_id===userId && plan.id===account?.request_id)
  const closing = !!student?.retirement
  const graduated = student?.stage === 'graduated'
  const showSettings = !closing && !members.initial && !members.error
  const editable = account && !closing && !user?.subject.is_admin && user?.subject.status === 'active'
    ? account : null
  const firstDisk = user?.subject.status === 'active' && !user.subject.is_admin && user.subject.tier === 'basic' &&
    (user.home.status === 'NOT_CONFIGURED' || (user.home.status === 'PROVISIONING' && user.home.quota.hard_limit_bytes == null))

  useEffect(() => {
    if (user?.home.status !== 'PROVISIONING') return
    let ticks = 0
    const timer = setInterval(() => ++ticks > 60 ? clearInterval(timer) : reload(), 5000)
    return () => clearInterval(timer)
  }, [user?.home.status,reload])

  return <div className="desk manage member-edit">
    <div className="member-nav">
      <Link className="setup-back" to="/admin/users"><ChevronLeft />{labels.usersTitle}</Link>
      <button className="btn btn-ghost icon-button" disabled={state.loading} onClick={members.refresh} aria-label="刷新成员"><RefreshCw /></button>
    </div>
    {members.dialogProps && <MemberDialog {...members.dialogProps}/>}
    {members.nameProps && <MemberNameDialog {...members.nameProps}/>}
    {members.notice && <Alert tone="success">{members.notice}</Alert>}
    {members.error ? <Alert tone="warning" action={<button className="btn btn-ghost" onClick={members.refresh}>重试</button>}>
      账号信息暂时不可用
    </Alert> : null}
    {!user && state.loading && <Skeleton lines={6} />}
    {state.error ? <ErrorState error={state.error} onRetry={reload} /> : null}
    {user && <>
      <header className="member-title">
        <div className="member-name">
          <h1>{user.subject.display_name?.trim() || user.subject.username}</h1>
          {editable && <MemberNameButton member={editable} open={members.editName} disabled={!!state.error}/>}
        </div>
        <Pill tone={graduated ? 'neutral' : closing ? 'warning' : user.subject.status === 'active' ? 'success' : 'danger'}>
          {graduated ? '已毕业' : closing ? '停用中' : user.subject.status === 'active' ? labels.active : labels.suspended}
        </Pill>
        {editable &&
          <button type="button" className="btn btn-secondary btn-small member-reset" disabled={!!state.error}
            onClick={()=>members.open(editable)}>重置密码</button>}
      </header>
      <details className="member-id">
        <summary>@{user.subject.username}{role && ' · '+roles[role]}{!closing && ' · '+tierLabel(user.subject.tier)}</summary>
        <code>{userId}</code><CopyButton value={userId} />
      </details>
      {members.initial && <Skeleton lines={3} />}
      {student && services && <StudentServices key={user.subject.status} plan={student} services={services}
        refresh={members.refresh} disabled={!!state.error} paused={user.subject.status==='suspended'}/>}
      {showSettings && firstDisk && role !== 'teacher' && <StudentSetupPanel key={user.subject.username} user={user} unavailable={!!state.error} />}
      {showSettings && <MemberDetails compact={firstDisk}>
        <UserEditor user={user} student={student} unavailable={!!state.error}
          onSaved={response=>{if(state.data)setUpdate({source:state.data,response})}} />
        <div className="desk-col">
          <section className="desk-panel">
            <header><h2>{labels.currentUse}</h2></header>
            <dl className="member-usage">
              <div><dt>CPU</dt><dd>{formatCpu(user.usage.cpu_millicores)}</dd></div>
              <div><dt>内存</dt><dd>{formatBytes(user.usage.memory_bytes)}</dd></div>
              <div><dt>标准 GPU</dt><dd>{user.usage.gpu_standard ?? '未知'}</dd></div>
              <div><dt>高级 GPU</dt><dd>{user.usage.gpu_premium ?? '未知'}</dd></div>
              <div><dt>工作区</dt><dd>{user.usage.workspaces ?? '未知'}</dd></div>
            </dl>
          </section>
          {user.home.status !== 'NOT_CONFIGURED' && <HomeSection user={user} unavailable={!!state.error} />}
        </div>
      </MemberDetails>}
    </>}
  </div>
}

function MemberDetails({ compact, children }: { compact: boolean; children: ReactNode }) {
  const body = <div className="member-body">{children}</div>
  if (!compact) return body
  return <details className="student-manual"><summary>账号与额度设置</summary>{body}</details>
}

function UserEditor({ user, student, unavailable, onSaved }: { user: AdminUser; student?: StudentService; unavailable:boolean; onSaved:(response:AdminUser)=>void }) {
  const managed = !!student
  const occupied = student ? activityLabel(student) : ''
  const { api } = usePortal()
  const current = memberSettings(user)
  const version = JSON.stringify([current,user.limits.scratch_bytes])
  const [edit, setEdit] = useState<{original:string; draft:MemberSettings}>()
  const draft = edit?.draft ?? current
  const changed = !!edit && version !== edit.original
  const [reason, setReason] = useState('')
  const note = textLimit(reason)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [confirm, setConfirm] = useState(false)
  const [saved, setSaved] = useState<AdminUser>()
  const lock = useRef(false)
  const form = useRef<HTMLFormElement>(null)
  const update = (patch:Partial<MemberSettings>) => {
    setSaved(undefined)
    setError(null)
    setEdit({original:edit?.original ?? version,draft:{...draft,...patch}})
  }
  const statusChanged = draft.status !== current.status
  const disabling = draft.status === 'suspended'
  const pauseBlocked = !!occupied && statusChanged && disabling
  const save = async (confirmed=false) => {
    if (unavailable || changed || lock.current || pauseBlocked) return
    setError(null)
    setSaved(undefined)
    try {
      if (form.current && Array.from(form.current.querySelectorAll('input')).some(input=>input.validity.badInput)) {
        throw new Error('请检查额度中的数值。')
      }
      const patch = memberPatch(user,draft,reason)
      if (statusChanged && !confirmed) {
        setConfirm(true)
        return
      }
      lock.current = true
      setBusy(true)
      const updated = await api.adminUpdateUser(user.subject.coder_user_id, patch, crypto.randomUUID())
      if (updated.subject.coder_user_id !== user.subject.coder_user_id) throw new Error('未能确认保存结果，请刷新成员。')
      onSaved(updated)
      setSaved(updated)
      setEdit(undefined)
      setReason('')
      setConfirm(false)
      refreshPortalData()
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409 && draft.limits.home_bytes !== current.limits.home_bytes) {
        const reason = failure.details?.reason
        setError(new Error(reason === 'home_shrink_unsupported' ? '个人盘只能扩容，不能调低已申请的容量。'
          : reason === 'below_used_bytes' ? labels.homeBelowUsed : labels.homeBusy))
      } else setError(failure)
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  const message = error ? error instanceof ApiError ? <ErrorState error={error} compact /> :
    <p className="field-error" role="alert">{error instanceof Error ? error.message : labels.saveFailed}</p> : null
  return <form className="desk-panel member-settings" ref={form} noValidate onSubmit={event=>{event.preventDefault();void save()}}>
    <header><h2>{managed ? '计算额度与门户状态' : labels.tierTitle}</h2></header>
    {saved && <SaveNotice saved={saved} user={user} />}
    {changed && <Alert tone="warning" title="成员设置已更新" action={
      <button type="button" className="btn btn-secondary" onClick={()=>{setEdit(undefined);setConfirm(false);setReason('');setError(null)}}>载入新设置</button>
    }>请核对最新值后再编辑。</Alert>}
    <fieldset disabled={unavailable || busy || changed}>
      {!managed && <Field label={labels.tier}>
        <select value={draft.tier} onChange={event=>update({tier:event.target.value as Tier})}>
          <option value="basic">基础成员</option><option value="gpu">GPU 成员</option><option value="advanced">全池成员</option>
        </select>
      </Field>}
      <Field label="门户账号状态" hint={occupied && current.status==='active' ? occupied+'，暂时无法停用。' : undefined}>
        <select value={draft.status} disabled={!!occupied && current.status==='active' && !statusChanged} onChange={event=>update({status:event.target.value as MemberSettings['status']})}>
          <option value="active">{labels.active}</option><option value="suspended" disabled={!!occupied && current.status==='active'}>{labels.suspended}</option>
        </select>
      </Field>
      {quotaFields.filter(([key])=>!managed || !key.startsWith('gpu_')).map(([key,label,scale])=><Field key={key} label={label}>
        <input type="number" min={0} step={scale===1 ? 1 : 'any'} value={draft.limits[key]} placeholder="未配置"
          onChange={event=>update({limits:{...draft.limits,[key]:event.target.value}})} />
      </Field>)}
      <div className="member-reason">
        <Field label={labels.changeReason} required hint={note.hint}>
          <input type="text" aria-invalid={note.excess > 0} value={reason} onChange={event=>{setReason(event.target.value);setError(null);setSaved(undefined)}}/>
        </Field>
      </div>
    </fieldset>
    {!confirm && message}
    <div className="member-save">
      <span className="muted small">{managed ? '留空表示未配置' : '留空表示未配置。调整等级会保留已签发的授权。'}</span>
      <button type="submit" className="btn btn-primary" disabled={unavailable || changed || busy || pauseBlocked}>
        {busy ? labels.submitting : labels.saveEntitlement}
      </button>
    </div>
    {confirm && !changed && <Modal title={disabling ? '确认停用门户账号？' : '确认恢复门户账号？'}
      onClose={()=>{if(!busy)setConfirm(false)}} footer={<>
        <button type="button" className="btn btn-ghost" disabled={busy} onClick={()=>setConfirm(false)}>返回</button>
        <button type="button" className={'btn ' + (disabling ? 'btn-danger' : 'btn-primary')} disabled={unavailable || busy || pauseBlocked}
          onClick={()=>save(true)}>{disabling ? '确认停用' : '确认恢复'}</button>
      </>}>
      <p>账号　<strong>{user.subject.username}</strong></p>
      {disabling && <p>该成员将无法新建或启动工作区。已有任务和网盘授权请分别核对。</p>}
      {pauseBlocked && <Alert tone="warning">{occupied}，暂时无法停用账号。</Alert>}
      <p>变更原因　{reason}</p>
      {message}
    </Modal>}
  </form>
}

function SaveNotice({saved,user}:{saved:AdminUser;user:AdminUser}) {
  const target = saved.limits.home_bytes
  if (saved.home.status !== 'PROVISIONING') return <Alert tone="success" title={labels.saved} />
  const actual = user.home.quota.hard_limit_bytes
  const ready = user.home.status==='READY' && target != null && actual===target && user.limits.home_bytes===target
  if (user.home.status==='FAILED') return <Alert tone="danger" title="个人磁盘调整失败" />
  return <Alert tone={ready ? 'success':'info'} title={ready ? copy.home.effectiveTitle : copy.home.adjustingTitle} />
}

function HomeSection({ user, unavailable }: { user: AdminUser; unavailable:boolean }) {
  const { api } = usePortal()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const home=user.home
  const actual=home.quota.hard_limit_bytes
  const ready=home.status==='READY' && actual != null && user.limits.home_bytes===actual
  const provision = async () => {
    if (busy || unavailable) return
    setBusy(true)
    setError(null)
    try {
      await api.adminProvisionHome(user.subject.coder_user_id,null,crypto.randomUUID())
      refreshPortalData()
    } catch (failure) {
      setError(failure)
    } finally {
      setBusy(false)
    }
  }

  const info=<HomeCard home={home} limitBytes={user.limits.home_bytes} isAdmin
    onProvision={home.status === 'FAILED' && user.subject.status === 'active' ? provision : undefined}
    busy={busy || unavailable} />
  return <section className="desk-panel member-disk-state">
    <header><h2>{labels.storageTitle}</h2>{ready && <Pill tone="success">已就绪</Pill>}</header>
    {error ? <ErrorState error={error} compact /> : null}
    {ready ? <>
      <dl className="member-usage">
        <div><dt>实际容量</dt><dd>{formatLimit(actual)}</dd></div>
        <div><dt>已用</dt><dd>{home.disk_usage?.status === 'fresh' ? formatBytes(home.disk_usage.used_bytes) : '暂无最新读数'}</dd></div>
      </dl>
      <details><summary>存储详情</summary>{info}</details>
    </> : info}
    {home.provision_task_id && home.status!=='PROVISIONING' && <details>
      <summary>历史配置任务</summary><code>{home.provision_task_id}</code>
    </details>}
  </section>
}
