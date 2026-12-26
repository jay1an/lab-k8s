import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import { activityLabel, gpuLabel, reducesGPU, sameOptions, type Services, type StudentService, type StudentChange } from '../../api/studentServices'
import { Alert, Modal } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import { StudentFields, advisorName } from './StudentFields'

const stages = {
  queued: '正在配置',
  portal: '待首次登录门户',
  disk: '个人盘准备中',
  cloud: '待学生首次登录网盘',
  teacher: '待导师首次登录网盘',
  ready: '已就绪',
  retry: '稍后自动重试',
  checking: '正在检查运行任务和论文',
  retiring: '正在停用账号',
  graduated: '已毕业 · 资料保留',
  blocked: '需要处理',
}

const issues: Record<string,string> = {
  running: '请先停止工作区，等排队或运行中的训练结束后再确认。',
  papers_review: '有论文等待导师审核，请处理后重新确认毕业。',
  papers_returned: '有论文退回待补交，请学生补交并完成归档后再确认毕业。',
  papers_queued: '归档回执尚未确认，请在网盘核对论文状态后再确认毕业。',
  papers_failed: '论文归档失败，请先在网盘处理，再确认毕业。',
  papers_unavailable: '暂时无法核对论文，请检查网盘服务后重新确认毕业。',
  identity: '账号关联已变化，请核对统一登录和网盘账号。',
  permission: '请检查账号状态和计算配置。',
  advisor: '导师关系未能确认，请核对导师名单。',
  occupied: '网盘已有同名文件夹，请先检查“我的项目”和“训练结果”。',
  changed: '资料或权限刚有变化，请刷新后核对。',
  mount: '网盘目录未能确认，请等文件传输结束后重试。',
  storage: '磁盘绑定未能确认，原盘保留。',
  training: '训练权限尚未同步。',
  credentials: '服务登录暂不可用，请联系运维。',
  unavailable: '暂时无法连接相关服务。',
  verification: '未能确认处理结果。',
  workspace: '暂时查不到工作区的状态。',
}

export function serviceStatus(plan: StudentService) {
  if (plan.stage === 'blocked' && plan.issue === 'running') return '请先停止工作区或训练'
  if (plan.retirement === 'retiring' && plan.issue) return '停用尚未完成'
  if (plan.stage === 'ready' && plan.busy) return activityLabel(plan)
  if (plan.stage === 'ready' && plan.storage_busy) return stages.disk
  return stages[plan.stage]
}

const storageWait = '个人盘正在配置，完成后才能确认毕业。'

function problem(error: unknown) {
  switch (error instanceof ApiError && error.details?.reason) {
    case 'student_busy': return issues.running
    case 'student_storage_busy': return storageWait
    case 'student_custom': return '该账号已有单独配置，请核对原有额度。'
    case 'student_needs_disk': return '请先开通计算和个人盘。'
    case 'services': return '请选择有效的导师和计算配置。'
    case 'student_changed':
    case 'student_retired': return '这个账号正在处理或已更新，请关闭后刷新。'
    default: return '暂时无法确认操作结果，请刷新后核对。'
  }
}

type Props = {
  plan: StudentService
  services: Services
  refresh: () => void
  compact?: boolean
  disabled?: boolean
  paused?: boolean
}

export function StudentServices({ plan, services, refresh, compact, disabled, paused }: Props) {
  const [open, setOpen] = useState<StudentService>()
  const [notice, setNotice] = useState('')
  const done = plan.stage === 'graduated'
  const stopping = Boolean(plan.retirement)
  // A temporary portal suspension must never need to be lifted before graduation.
  const graduateOnly = !!paused && !stopping
  const { settings, observed } = plan
  const advisors = services.advisors_available
    ? settings.advisors.map(key=>advisorName(services.advisors.find(a=>a.key===key)))
    : settings.advisors.length ? ['名单暂不可用'] : []
  const issue = plan.issue && (issues[plan.issue] ?? issues.verification)
  const label = serviceStatus(plan)

  function complete(message: string) {
    setOpen(undefined)
    setNotice(message)
    refresh()
  }
  const action = !done && <button type="button" className="btn btn-secondary btn-small"
    onClick={()=>{setNotice('');setOpen(plan)}} disabled={disabled || (graduateOnly && (plan.busy || plan.storage_busy))}>
    {stopping ? '查看进度' : graduateOnly ? '毕业停用' : '管理权限'}
  </button>
  const dialog = open && !disabled && !done && <ServiceDialog initial={open} current={plan} services={services}
    graduateOnly={graduateOnly}
    close={()=>setOpen(undefined)} complete={complete} />
  if (compact) return <>{action}{dialog}</>
  return <section className="desk-panel student-summary" aria-label="学生权限">
    <header>
      <h2>学生权限</h2>
      <span role="status" className={issue ? 'service-issue' : ''}>{label}</span>
      {action}
    </header>
    {done ? <p>统一登录、工作区和网盘访问已关闭。个人盘、实验盘、网盘文件和已归档论文均保留。</p> : <>
      <dl>
        <div><dt>GPU 权限</dt><dd>{!plan.compute ? '未开通计算' : gpuLabel(settings) +
          ((settings.gpus || settings.training) && !observed.training ? ' · 训练待开通' : '')}</dd></div>
        <div><dt>实验盘</dt><dd>{settings.exchange ? (observed.exchange ? '10 GiB · 已连接' : '10 GiB · 待连接网盘')
          : observed.exchange ? '正在关闭' : '未开通'}</dd></div>
        <div><dt>网盘项目目录</dt><dd>{settings.projects ? (observed.projects ? '已显示' : '待显示')
          : observed.projects ? '正在关闭' : '未开通'}</dd></div>
        <div><dt>指导老师</dt><dd>{advisors.join('、') || '未绑定'}
          {(settings.advisors.length !== observed.advisors.length || settings.advisors.some(k=>!observed.advisors.includes(k))) && ' · 待同步'}
        </dd></div>
      </dl>
      {issue && <Alert tone="warning">{issue}</Alert>}
      {notice && !issue && <p role="status">{notice}</p>}
    </>}
    {dialog}
  </section>
}

type DialogProps = {
  graduateOnly: boolean
  initial: StudentService
  current: StudentService
  services: Services
  close: () => void
  complete: (message: string) => void
}

function ServiceDialog({ initial, current, services, close, complete, graduateOnly }: DialogProps) {
  const { api } = usePortal()
  const [draft, setDraft] = useState(initial.settings)
  const [graduate, setGraduate] = useState(graduateOnly)
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const confirmation = useRef<HTMLInputElement>(null)
  const stale = current.id !== initial.id || current.revision !== initial.revision
  const saved = sameOptions(draft, initial.settings)
  const closing = !!current.retirement
  const retry = (closing || !current.issue?.startsWith('papers_')) && (current.stage === 'blocked' || current.stage === 'retry') && !(current.busy && current.issue === 'running')
  const closesExchange = (initial.settings.exchange || current.observed.exchange) && !draft.exchange
  const reducing = closesExchange || reducesGPU(initial.settings, draft)
  const running = current.busy && (graduate || reducing)
  const cannotGraduate = current.busy || current.storage_busy
  const pending = current.busy
    ? (current.activity?.training === 'queued' && !current.activity.workspace
      ? '请等训练结束，或请学生取消排队。'
      : current.activity && !current.activity.workspace && !current.activity.training
        ? '请等 GPU 额度释放后再操作。' : issues.running)
    : current.storage_busy ? storageWait : ''
  const changed = () => { setError(''); setConfirm('') }

  useEffect(()=>{if (graduate) confirmation.current?.focus()}, [graduate])

  async function send(action: StudentChange['action']) {
    if (lock.current || !api.adminStudentServices || stale || running ||
      (graduateOnly && action!=='graduate') || (closing && action!=='retry') ||
      (action==='graduate' && (cannotGraduate || confirm!==initial.username))) return
    const input = { username:initial.username, revision:initial.revision }
    const change: StudentChange = action==='save' ? {...input, action, settings:draft}
      : action==='graduate' ? {...input, action, confirm} : {...input, action}
    lock.current = true
    setBusy(true)
    setError('')
    try {
      await api.adminStudentServices(initial.id, change, crypto.randomUUID())
      complete(action === 'save' ? '设置已保存' : action === 'retry' ? '已请求重试' : '已提交毕业检查')
    } catch (err) {
      setError(problem(err))
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  const stage = serviceStatus(current)
  return <Modal title={graduate ? '确认毕业停用' : '管理学生权限'} onClose={()=>{if (!busy) close()}} footer={<>
    {graduate ? <>
      <button type="button" className="btn btn-ghost" disabled={busy} onClick={()=>{
        if (graduateOnly) close()
        else { changed(); setGraduate(false) }
      }}>{graduateOnly ? '取消' : '返回'}</button>
      <button type="button" className="btn btn-danger" onClick={()=>send('graduate')}
        disabled={busy || stale || cannotGraduate || closing || confirm!==initial.username}>确认毕业停用</button>
    </> : <>
      <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>{closing ? '关闭' : '取消'}</button>
      {retry && saved && <button type="button" className="btn btn-primary" onClick={()=>send('retry')} disabled={busy || stale}>重试</button>}
      {!closing && !(retry && saved) && <button type="button" className="btn btn-primary"
        onClick={()=>send('save')} disabled={busy || stale || saved || running}>{busy ? '正在保存…' : '保存设置'}</button>}
    </>}
  </>}>
    <div className="student-dialog">
      <div className="member-target"><strong>{initial.username}</strong><span>{stage}</span></div>
      {stale && <Alert tone="warning">账号已更新，请关闭窗口后重新核对。</Alert>}
      {graduate ? <>
        <p>将停用门户、Coder 和网盘，退出已有登录并解除导师绑定。毕业后不能从这里直接恢复账号。</p>
        <p>保留个人盘、实验盘、网盘文件和已归档论文。待审核、待补交或归档未完成的论文会暂停办理。</p>
        <label className="field">输入账号 {initial.username} 确认
          <input ref={confirmation} value={confirm} autoComplete="off" spellCheck={false}
            onChange={e=>setConfirm(e.target.value)} disabled={busy || stale}/>
        </label>
      </> : <>
        {current.issue && !(current.busy && current.issue==='running') && <Alert tone="warning">{issues[current.issue] ?? issues.verification}</Alert>}
        {!closing && <>
          <StudentFields services={services} value={draft} compute={initial.compute}
            disabled={busy || stale} onChange={value=>{setDraft(value);changed()}}/>
          {!current.busy && closesExchange && <p>将关闭网盘和工作区的实验盘入口。再次开通时仍使用原盘。</p>}
          {initial.settings.projects && !draft.projects && <p>将隐藏网盘的“我的项目”和“训练结果”，个人盘中的文件保留。</p>}
          <div className="graduate-action">
            <span>{pending || '停用账号，保留学生资料'}</span>
            <button type="button" className="btn btn-ghost" disabled={busy || stale || cannotGraduate || !saved}
              onClick={()=>{changed();setGraduate(true)}}>毕业停用</button>
          </div>
        </>}
      </>}
      {graduate && pending && <Alert tone="warning">{pending}</Alert>}
      {error && <Alert tone="danger">{error}</Alert>}
    </div>
  </Modal>
}
