import { Layers, Plus } from 'lucide-react'
import { useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import {
  type ResourceTemplate,
  templateGPU,
  templateRef,
  type TemplateSpec,
  templateIssue,
  templateFields,
} from '../../api/resourceTemplates'
import { key, choiceLabel, type StudentCatalog } from '../../api/studentCatalog'
import { emptyOptions, gpuLabel } from '../../api/studentServices'
import type { StudentProfile } from '../../api/studentSetup'
import { Alert, Field, Modal, Skeleton } from '../../components/ui'
import { useMutationKey } from '../../hooks/useMutationKey'
import { capacityText, useResourceTemplates } from '../../hooks/useResourceTemplates'
import { usePortal } from '../../portal/PortalProvider'
import './templates.css'

type Props = { catalog: StudentCatalog; profiles: StudentProfile[] }
type Action = { kind: 'edit'; template?: ResourceTemplate } | { kind: 'archive'; template: ResourceTemplate }

export function TemplateManager({ catalog, profiles }: Props) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" className="btn btn-secondary" onClick={() => setOpen(true)}>
        <Layers aria-hidden />
        资源模板
      </button>
      {open && <TemplateList catalog={catalog} profiles={profiles} close={() => setOpen(false)} />}
    </>
  )
}

function TemplateList({ catalog, profiles, close }: Props & { close: () => void }) {
  const templates = useResourceTemplates()
  const [action, setAction] = useState<Action>()
  const [notice, setNotice] = useState('')
  const back = () => {
    setAction(undefined)
    templates.reload()
  }
  if (action)
    return (
      <ChangeTemplate
        action={action}
        catalog={catalog}
        profiles={profiles}
        back={back}
        done={(message) => {
          setNotice(message)
          back()
        }}
      />
    )
  return (
    <Modal
      title="资源模板"
      onClose={close}
      description="新建账号时可选，也可单独套用给已有成员。"
      footer={
        <button
          type="button"
          className="btn btn-primary"
          disabled={!!templates.error || templates.loading}
          onClick={() => setAction({ kind: 'edit' })}
        >
          <Plus aria-hidden />
          新建模板
        </button>
      }
    >
      {notice && (
        <p role="status" className="template-notice">
          {notice}
        </p>
      )}
      {templates.error ? (
        <Alert
          tone="warning"
          action={
            <button className="btn btn-secondary" onClick={templates.reload}>
              重试
            </button>
          }
        >
          暂时无法读取模板。
        </Alert>
      ) : templates.loading ? (
        <Skeleton lines={3} />
      ) : templates.data?.length ? (
        <ul className="template-list">
          {templates.data.map((t) => (
            <li key={t.id}>
              <div>
                <strong>{t.name}</strong>
                <small>{capacityText(t)}</small>
                <small>
                  {gpuLabel({ ...emptyOptions(), ...templateGPU(t) })} · 模拟 {t.monthly_credits} 分/月
                </small>
              </div>
              <div className="template-tools">
                <button
                  className="btn btn-secondary btn-small"
                  type="button"
                  aria-label={'编辑 ' + t.name}
                  onClick={() => setAction({ kind: 'edit', template: t })}
                >
                  编辑
                </button>
                <button
                  className="btn btn-ghost btn-small"
                  type="button"
                  aria-label={'停用 ' + t.name}
                  onClick={() => setAction({ kind: 'archive', template: t })}
                >
                  停用
                </button>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">还没有自定义模板。可将常用的计算额度、个人盘和 GPU 权限保存为一套配置。</p>
      )}
    </Modal>
  )
}

function ChangeTemplate({
  action,
  catalog,
  profiles,
  back,
  done,
}: Props & { action: Action; back: () => void; done: (message: string) => void }) {
  const { api } = usePortal()
  const original = action.template
  const [ref] = useState(() => (original ? templateRef(original) : { id: crypto.randomUUID(), revision: 0 }))
  const initial = original || profiles.find((p) => p.key === 'research') || profiles[0]
  const [name, setName] = useState(original?.name ?? '')
  const [inputs, setInputs] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      templateFields.map(([field]) => [
        field,
        String(field === 'monthly_credits' ? (original?.monthly_credits ?? 60) : (initial?.[field] ?? '')),
      ]),
    ),
  )
  const choices = catalog.gpu_choices
  const [gpu, setGPU] = useState(() =>
    key(
      original ? templateGPU(original) : (choices.find((c) => c.default_for === 'research') ?? { gpus: 0 }),
    ),
  )
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const nextKey = useMutationKey()
  const lock = useRef(false)
  const archive = action.kind === 'archive'
  const close = () => {
    if (!lock.current) back()
  }
  async function save() {
    if (lock.current || !api.resourceTemplates) return
    const choice = choices.find((c) => key(c) === gpu)
    const numeric = (field: string) => (inputs[field]?.trim() ? Number(inputs[field]) : NaN)
    const spec: TemplateSpec = {
      name: name.trim(),
      cores: numeric('cores'),
      memory_gib: numeric('memory_gib'),
      workspaces: numeric('workspaces'),
      home_gib: numeric('home_gib'),
      monthly_credits: numeric('monthly_credits'),
      gpus: choice?.gpus ?? -1,
      training: choice?.training ?? '',
    }
    const issue = templateIssue(spec)
    if (!archive && issue) {
      setError(issue)
      return
    }
    lock.current = true
    setBusy(true)
    setError('')
    try {
      if (action.kind === 'archive') {
        await api.resourceTemplates.archive(ref, nextKey(ref))
        done('已停用「' + action.template.name + '」。已有账号不受影响。')
      } else {
        await api.resourceTemplates.save(ref, spec, nextKey({ ref, spec }))
        done('已保存「' + spec.name + '」。')
      }
    } catch (e) {
      const reason = e instanceof ApiError ? e.details?.reason : undefined
      setError(
        reason === 'template_name'
          ? '已有同名模板，请更换名称。'
          : reason === 'template_changed'
            ? '模板已变更，请返回列表重新查看。'
            : '未能确认保存结果，请重试或返回列表核对。',
      )
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  return (
    <Modal
      title={archive ? '停用资源模板？' : original ? '编辑资源模板' : '新建资源模板'}
      onClose={close}
      dismissDisabled={busy}
      description={!archive && original ? '修改只在下次选用时生效。' : undefined}
      footer={
        <>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={close}>
            返回列表
          </button>
          <button
            className={archive ? 'btn btn-danger' : 'btn btn-primary'}
            form="template-editor"
            type="submit"
            disabled={busy}
          >
            {busy ? '正在提交…' : archive ? '确认停用' : '保存模板'}
          </button>
        </>
      }
    >
      <form
        id="template-editor"
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
      >
        {action.kind === 'archive' ? (
          <p>
            停用后将不能再选择「{action.template.name}」。已创建的账号保留原配置，包括尚未首次登录的账号。
          </p>
        ) : (
          <fieldset className="template-fields" disabled={busy}>
            <Field label="模板名称">
              <input
                placeholder="例如 视觉组 · 双卡训练"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            {templateFields.map(([field, label, min, max]) => (
              <Field key={field} label={label}>
                <input
                  type="number"
                  min={min}
                  max={max}
                  step={1}
                  value={inputs[field]}
                  onChange={(event) => setInputs({ ...inputs, [field]: event.target.value })}
                />
              </Field>
            ))}
            <Field label="GPU 权限">
              <select value={gpu} onChange={(event) => setGPU(event.target.value)}>
                {!choices.some((c) => key(c) === gpu) && (
                  <option value={gpu} disabled>
                    请选择新权限
                  </option>
                )}
                {choices.map((c) => (
                  <option key={key(c)} value={key(c)}>
                    {choiceLabel(c)}
                  </option>
                ))}
              </select>
            </Field>
          </fieldset>
        )}
        {error && (
          <p role="alert" className="field-error">
            {error}
          </p>
        )}
      </form>
    </Modal>
  )
}
