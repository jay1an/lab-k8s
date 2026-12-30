import { useRef, useState } from 'react'
import { BadgeCheck, Check, CircleDashed, LoaderCircle } from 'lucide-react'
import { ApiError } from '../../api/client'
import type { AdminUser } from '../../api/types'
import { sameTemplate, templateRef, type ResourceTemplate } from '../../api/resourceTemplates'
import { useResourceTemplates } from '../../hooks/useResourceTemplates'
import type { StudentProfile, StudentSetup } from '../../api/studentSetup'
import { Alert, Modal, Skeleton } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { refreshPortalData } from '../../lib/refresh'
import { usePortal } from '../../portal/PortalProvider'

const names = { starter: '入门开发', research: '日常科研', custom: '自定义配置' }
type Choice = StudentProfile | (ResourceTemplate & {key:'custom'})
const choiceKey=(p:Choice)=>p.key==='custom'?p.id+':'+p.revision:p.key
const choiceName=(p:Choice)=>p.key==='custom'?p.name:names[p.key]
const blocked = {
  suspended: '账号已停用',
  disabled: '暂未开放新成员开通',
  existing_setup: '成员已有单独配置，无法套用初始方案。',
  ineligible: '此账号不符合首次开通条件。',
}

type Props = {
  user: AdminUser
  unavailable: boolean
}

function summary(profile: Choice) {
  return `${profile.cores} 核 CPU · ${profile.memory_gib} GiB 内存 · ${profile.home_gib} GiB 个人盘`
}

function Preparing({ view }: { view: Exclude<StudentSetup, { stage: 'available' | 'blocked' }> }) {
  if (view.stage === 'failed') return <Alert tone="danger" title="个人盘准备失败">请核对个人盘状态后重试。</Alert>
  const active = view.stage === 'namespace' ? 0 : view.stage === 'storage' ? 1 : 2
  return <section className="desk-panel student-setup" role="status">
    <header><h2>{names[view.profile]} · {active === 2 ? '可使用' : '正在开通'}</h2></header>
    <ol>{['配置工作区', '准备个人盘', '可使用'].map((step, index) => {
      const done = index < active || active === 2
      const Icon = done ? BadgeCheck : index === active ? LoaderCircle : CircleDashed
      return <li key={step} aria-current={index === active ? 'step' : undefined}>
        <Icon size={18} aria-hidden />{step}
      </li>
    })}</ol>
  </section>
}

export function StudentSetupPanel({ user, unavailable }: Props) {
  const { api } = usePortal()
  const { coder_user_id: id, username } = user.subject
  // The member view already refreshes while provisioning. Reuse that cadence.
  const setup = useAsync(async () => api.adminStudentSetup(id), [api, id, user])
  const [key, setKey] = useState<string>()
  const templates = useResourceTemplates(setup.data?.stage==='available')
  const [confirmation, setConfirmation] = useState<Choice>()
  const [accepted, setAccepted] = useState<StudentSetup>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const data = setup.data?.stage === 'available' && accepted ? accepted : setup.data

  if (setup.error || unavailable) return <Alert tone="warning" title="无法确认成员开通状态"
    action={<button type="button" className="btn btn-secondary" onClick={refreshPortalData}>重新检查</button>} />
  if (!data) return <Skeleton lines={2} />
  if (data.stage === 'blocked') {
    if (user.home.status !== 'NOT_CONFIGURED') return null
    return <Alert tone="info" title={blocked[data.reason]} />
  }
  if (data.stage !== 'available') return <Preparing view={data} />

  const choices: Choice[] = [...data.options,...(templates.data??[]).map(t=>({...t,key:'custom' as const}))]
  const chosen = key ? choices.find(p=>choiceKey(p)===key) : data.options[0]
  const changed = confirmation && (!chosen || choiceKey(chosen) !== choiceKey(confirmation) || summary(chosen) !== summary(confirmation)
    || chosen.workspaces !== confirmation.workspaces)
  const enroll = async () => {
    if (lock.current || !chosen || !confirmation || changed || setup.loading || user.home.status !== 'NOT_CONFIGURED') return
    lock.current = true
    setBusy(true)
    setError('')
    try {
      const template=chosen.key==='custom'?templateRef(chosen):undefined
      const result = template
        ? await api.adminEnrollStudent(id, username, chosen.key, crypto.randomUUID(), template)
        : await api.adminEnrollStudent(id, username, chosen.key, crypto.randomUUID())
      if (!('profile' in result) || result.profile !== chosen.key || !sameTemplate(result.template,template)) throw new Error('开通状态待确认')
      setAccepted(result)
      refreshPortalData()
    } catch (failure) {
      setConfirmation(undefined)
      setError(failure instanceof ApiError && failure.status === 409
        ? '账号或方案有变动，已重新检查。' : '未能确认开通结果，请刷新后核对。')
      refreshPortalData()
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return <section className="desk-panel student-setup" aria-label="开通开发环境">
    <header><h2>开通开发环境</h2><span className="muted small">仅 CPU</span></header>
    <fieldset disabled={busy} aria-label="选择初始配置">
      {choices.map(profile => <label key={choiceKey(profile)}>
        <input type="radio" name="student-profile" value={choiceKey(profile)} checked={!!chosen && choiceKey(chosen) === choiceKey(profile)}
          onChange={() => { setKey(choiceKey(profile)); setError('') }} />
        <span>
          <strong>{choiceName(profile)}</strong>
          <span>{summary(profile)}</span>
          <span>可同时运行 {profile.workspaces} 个工作区</span>
        </span>
      </label>)}
    </fieldset>
    {!!templates.error && <Alert tone="warning" action={<button className="btn btn-ghost" onClick={templates.reload}>重试</button>}>无法读取自定义模板。</Alert>}
    {!chosen && <p role="alert">模板已变更，请重新选择。</p>}
    {error && <p role="alert" className="field-error">{error}</p>}
    <footer>
      <span className="muted small">开通后由学生自行创建工作区。</span>
      <button type="button" className="btn btn-primary" disabled={!chosen || busy || setup.loading || user.home.status !== 'NOT_CONFIGURED'}
        onClick={() => setConfirmation(chosen)}>开通开发环境</button>
    </footer>
    {confirmation && <Modal title={'为 @' + username + ' 开通开发环境？'} onClose={() => { if (!busy) setConfirmation(undefined) }}
      footer={<>
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => setConfirmation(undefined)}>取消</button>
        <button type="button" className="btn btn-primary" disabled={busy || changed || setup.loading} onClick={enroll}>
          {busy ? '正在开通' : <><Check size={16} aria-hidden />确认开通</>}
        </button>
      </>}>
      <p><strong>{choiceName(confirmation)}</strong> · 最多 {confirmation.workspaces} 个并发工作区</p>
      <p>{summary(confirmation)}</p>
      {confirmation.key==='custom' && <p>每月模拟 {confirmation.monthly_credits} 分。首次开通仅配置 CPU 工作区，GPU 权限请另行设置。</p>}
      {changed && <Alert tone="warning" title="配置已变动，请重新选择。" />}
    </Modal>}
  </section>
}
