import { useEffect, useRef, useState, type FormEvent } from 'react'
import { BookOpen, Eye, EyeOff, GraduationCap } from 'lucide-react'
import { ApiError } from '../../api/client'
import type { CreatedMember, MemberProfile, MemberRole } from '../../api/members'
import type { StudentProfile } from '../../api/studentSetup'
import { emptyOptions, sameOptions, type Services, type StudentOptions } from '../../api/studentServices'
import { sameTemplate, templateGPU, templateRef, type ResourceTemplate } from '../../api/resourceTemplates'
import { capacityText, useResourceTemplates } from '../../hooks/useResourceTemplates'
import { chooseGPU, planDefaults } from '../../api/studentCatalog'
import { StudentFields, computeChoice } from './StudentFields'
import { Alert, Field, Modal } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import './members.css'

export const plans = { starter: '入门开发', research: '日常科研', custom: '自定义配置', none: '暂不开通计算' }
export const roles = { student: '学生', teacher: '老师', both: '学生 / 老师' }

type Props = {
  target?: CreatedMember
  profiles: StudentProfile[]
  services?: Services
  close: () => void
  complete: (message: string) => void
  refresh: () => void
}

type InputKey = 'username' | 'display_name' | 'password'
type Problem = { field?: InputKey; message: string }

function errorMessage(err: unknown, reset: boolean) {
  const reason = err instanceof ApiError ? err.details?.reason : null
  switch (reason) {
    case 'username': return '请换一个账号。可用 3 至 32 位小写字母或数字，中间可加短横线。'
    case 'display_name': return '请检查姓名，或留空使用账号。'
    case 'password': return '密码需为 5 至 128 个字符，首尾不能有空格。'
    case 'taken': return '这个账号已存在，请换一个账号或在成员列表中查看。'
    case 'changed': return '账号或权限已有变动，请刷新成员列表后再确认。'
    case 'services': return '请核对 GPU、实验盘和导师。导师名单可能已更新。'
    case 'template_changed': return '模板已变更，请重新选择资源模板。'
    case 'profile':
    case 'disabled': return '可选配置已改变，请关闭窗口并刷新。'
    default: return reset ? '暂时无法确认重置结果，请核对账号后重试。' : '暂时无法确认创建结果。可在这里重试，或刷新成员列表查看进度。'
  }
}

export function MemberDialog({target, profiles, services, close, complete, refresh}: Props) {
  const { api } = usePortal()
  const reset = !!target && target.stage !== 'incomplete'
  const [requestId] = useState(()=>target?.request_id ?? crypto.randomUUID())
  const [username, setUsername] = useState(target?.username ?? '')
  const [name, setName] = useState(target?.display_name ?? '')
  const [role, setRole] = useState<MemberRole>(target?.role ?? 'student')
  const [plan, setPlan] = useState<MemberProfile>(target?.profile ?? profiles[0]?.key ?? 'none')
  const [settings, setSettings] = useState(() => {
    if (target || !services) return target?.services ?? emptyOptions()
    return planDefaults(services.catalog, plan, emptyOptions())
  })
  const templates = useResourceTemplates(!target && !!services && role === 'student')
  const [custom, setCustom] = useState<ResourceTemplate>()
  const gpuEdited = useRef(false)
  function choosePlan(value: string) {
    const selected = templates.data?.find(t => t.id === value)
    setProblem(undefined)
    setCustom(selected)
    if (selected) {
      setPlan('custom')
      gpuEdited.current = false
      setSettings(old => chooseGPU(templateGPU(selected), old))
      return
    }
    const next = value === 'none' ? value : profiles.find(p => p.key === value)?.key
    if (!next) return
    setPlan(next)
    if (!target && services && !gpuEdited.current) setSettings(old => planDefaults(services.catalog, next, old))
  }
  function chooseSettings(next: StudentOptions) {
    if (settings.gpus !== next.gpus || settings.training !== next.training) gpuEdited.current = true
    setSettings(next)
  }
  const [visible, setVisible] = useState(false)
  const [problem, setProblem] = useState<Problem>()
  const [busy, setBusy] = useState(false)
  const [uncertain, setUncertain] = useState(false)
  const submitting = useRef(false)
  const account = useRef<HTMLInputElement>(null)
  const displayName = useRef<HTMLInputElement>(null)
  const password = useRef<HTMLInputElement>(null)
  const profile = role === 'teacher' ? 'none' : plan
  const chosen = profile === 'custom' ? custom : profiles.find(p=>p.key === profile)
  const stale = !target && !uncertain && profile === 'custom' &&
    (!custom || !templates.data?.some(item => sameTemplate(custom, item)))
  const options = role==='student' ? computeChoice(settings, profile !== 'none') : emptyOptions()
  const title = reset ? '重置密码' : target ? '继续创建账号' : '新建账号'
  const submitLabel = reset ? '确认重置' : target ? '继续创建' : uncertain ? '重试创建' : '创建账号'

  useEffect(() => {
    if (!problem?.field || busy) return
    const field = {username: account, display_name: displayName, password}[problem.field].current
    field?.focus()
  }, [busy, problem])

  function inputState(key: InputKey) {
    const invalid = problem?.field === key
    return {
      'aria-invalid': invalid,
      'aria-describedby': invalid ? 'member-error' : key === 'password' ? 'member-credential-note' : undefined,
      onInput: () => { if (invalid) setProblem(undefined) },
    }
  }

  function feedback(key: InputKey) {
    return problem?.field === key && <span id="member-error" className="field-error" role="alert">{problem.message}</span>
  }

  function dismiss() {
    if (submitting.current) return
    if (password.current) password.current.value = ''
    close()
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting.current || !password.current) return
    // A native maxLength silently truncates pasted identifiers. Keep all
    // characters visible and reject the entire value before any write.
    const login = username.trim()
    const display = name.trim()
    if (login.length < 3 || login.length > 32 || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(login)) {
      setProblem({field:'username', message:'账号需为 3 至 32 位小写字母或数字，中间可加单个短横线。'})
      return
    }
    if ([...display].length > 64) {
      setProblem({field:'display_name', message:'姓名最多可填 64 个字符，也可以留空。'})
      return
    }
    const value = password.current.value
    if (value.trim() !== value || [...value].length < 5 || [...value].length > 128) {
      setProblem({field:'password', message:'密码需为 5 至 128 个字符，首尾不能有空格。'})
      return
    }
    if (stale) return
    const template = target?.template ?? (profile === 'custom' && custom ? templateRef(custom) : undefined)
    const draft = {
      username: login, display_name: display, role, profile, request_id: requestId,
      ...(template ? {template} : {}),
      ...(template || !sameOptions(options) ? { services: options } : {}),
    }
    submitting.current = true
    setBusy(true)
    setVisible(false)
    setProblem(undefined)
    try {
      let message: string
      if (reset) {
        if (!api.adminResetMember) throw new Error()
        await api.adminResetMember(target, value)
        message = `已重置 ${draft.username} 的密码，下次登录时需本人修改。`
      } else {
        if (!api.adminCreateMember) throw new Error()
        const member = await api.adminCreateMember(draft, value)
        message = member.replayed ? draft.username+' 已创建，本次未更改密码。'
          : `已创建${roles[role]}账号 ${draft.username}。` + (profile === 'none' ? '' : `首次登录门户后开通${template && custom ? custom.name : plans[profile]}。`)
      }
      if (password.current) password.current.value = ''
      complete(message)
    } catch (err) {
      // A lost response may already have reserved this request ID. Retry
      // only the original account, without silently changing its identity.
      if (!target && (!(err instanceof ApiError) || err.status === 0 || err.status >= 500 || err.retryable)) {
        setUncertain(true)
      }
      const reason = err instanceof ApiError ? err.details?.reason : null
      if (reason === 'template_changed') templates.reload()
      const field = reason === 'password' ? 'password'
        : target || uncertain ? undefined
        : reason === 'username' || reason === 'taken' ? 'username'
        : reason === 'display_name' ? 'display_name' : undefined
      setProblem({field, message:errorMessage(err, reset)})
      refresh()
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  return <Modal title={title} onClose={dismiss} footer={<>
    <button className="btn btn-ghost" type="button" onClick={dismiss} disabled={busy}>取消</button>
    <button className="btn btn-primary" form="member-action" type="submit" disabled={busy || !!stale}>
      {busy ? '正在提交…' : submitLabel}
    </button>
  </>}>
    <form className={'member-form' + (services && !target && !uncertain ? ' member-create' : '')} id="member-action" autoComplete="off" onSubmit={submit}>
      {target || uncertain ? <div className="member-target">
        <strong>{username.trim()}</strong>
        <span>{[name.trim(), roles[role], !reset && role==='student' && plans[profile]].filter(Boolean).join(' · ')}</span>
      </div> : <>
        <fieldset className="member-roles" aria-label="身份" disabled={busy}>
          {(['student','teacher'] as const).map(key => {
            const Icon = key === 'student' ? GraduationCap : BookOpen
            return <label key={key}>
              <input type="radio" name="role" value={key} checked={role === key} onChange={()=>setRole(key)}/>
              <span><Icon size={18} aria-hidden="true"/>{roles[key]}</span>
            </label>
          })}
        </fieldset>
        <div className="member-identity-fields">
        <div className="member-entry">
          <Field label="账号">
            <input data-initial-focus ref={account} {...inputState('username')} autoComplete="off" autoCapitalize="none" spellCheck={false}
              value={username} onChange={e=>setUsername(e.target.value.toLowerCase())} required disabled={busy}
              onPaste={event=>{
                if (/[\r\n\t]/.test(event.clipboardData.getData('text').trim())) {
                  event.preventDefault()
                  setUsername('')
                  setProblem({field:'username', message:'请一次粘贴一个账号。'})
                }
              }}
              placeholder="学号或用户名，3 至 32 位"/>
          </Field>
          {feedback('username')}
        </div>
        <div className="member-entry">
          <Field label="姓名（选填）">
            <input ref={displayName} {...inputState('display_name')} disabled={busy}
              value={name} onChange={e=>setName(e.target.value)} placeholder="留空显示账号" autoComplete="off"/>
          </Field>
          {feedback('display_name')}
        </div>
        </div>
      </>}
      <div className="member-password">
        <label className="field-label" htmlFor="initial-password">{reset ? '新密码' : '初始密码'}</label>
        <div>
          <input id="initial-password" data-initial-focus={target ? true : undefined} ref={password} type={visible ? 'text' : 'password'} required
            disabled={busy} placeholder="至少 5 个字符" autoComplete="new-password" spellCheck={false}
            {...inputState('password')} />
          <button type="button" className="icon-button" aria-label={visible ? '隐藏密码' : '显示密码'}
            disabled={busy} onClick={()=>setVisible(v=>!v)}>
            {visible ? <EyeOff size={18}/> : <Eye size={18}/>}
          </button>
        </div>
        {feedback('password') || <small id="member-credential-note">
          {reset ? '下次登录时需本人修改密码。' : '首次登录时需本人修改密码。'}
        </small>}
      </div>
      {!target && !uncertain && role==='student' && <>
        <Field label={api.resourceTemplates ? '资源模板' : '计算额度'} hint={chosen
          ? capacityText(chosen) + (custom ? ' · 模拟 '+custom.monthly_credits+' 分/月' : '')
          : undefined}>
          <select aria-label="资源模板" value={stale?'':custom?.id??plan} disabled={busy} onChange={e=>choosePlan(e.target.value)}>
            {stale && <option value="" disabled>模板已变更，请重新选择</option>}
            {profiles.map(p=><option key={p.key} value={p.key}>{plans[p.key]}</option>)}
            {!!templates.data?.length && <optgroup label="自定义模板">{templates.data.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</optgroup>}
            <option value="none">{plans.none}</option>
          </select>
        </Field>
        {!!templates.error && <Alert tone="warning" action={<button type="button" className="btn btn-ghost" onClick={templates.reload}>重试</button>}>自定义模板暂时无法加载。</Alert>}
      </>}
      {!target && !uncertain && role === 'student' && services && <StudentFields
        services={services} value={options} compute={profile!=='none'} disabled={busy} onChange={chooseSettings} />}
      {problem && !problem.field && <Alert tone="danger">{problem.message}</Alert>}
    </form>
  </Modal>
}
