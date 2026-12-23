import { useEffect, useRef, useState } from 'react'
import type { CreationOption, Environment, EnvironmentVersion } from '../../api/environments'
import { actionError, lookupVersionBinding, type VersionBinding } from '../../api/coderWorkspaces'
import { r15Client } from '../../api/r15-adapter'
import { ErrorState, Field, Modal } from '../../components/ui'
import { usePortal } from '../../portal/PortalProvider'
import { useGPUTypes } from '../../hooks/useGPUTypes'

const digestPattern = /^[^\s@]+@sha256:[0-9a-f]{64}$/
const codePattern = /^[a-z][a-z0-9-]{2,63}$/
const labelPattern = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/
const validImage = (ref: string) => digestPattern.test(ref) && !ref.includes(':latest')
type Finish = (message?: string) => void

export function publicationReady(v:EnvironmentVersion) {
  return !!(v.coder_template_id && v.coder_template_version_id && validImage(v.image_ref || '') &&
    v.build_evidence?.trim() && v.verification_evidence?.trim() &&
    (v.image_ref?.startsWith('registry.lab.internal/') || v.creation_options?.length))
}

export function useEnvironmentChange(close: Finish) {
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState<unknown>(null)
  const lock = useRef(false)
  async function save(write:()=>Promise<boolean>,message:string) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setError(null)
    try {
      if (!await write()) throw new Error('请刷新列表，确认登记结果')
      close(message)
    } catch (e) {
      setError(e)
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  return { busy, save, cancel:()=>{if (!lock.current) close()},
    failure:error ? <ErrorState error={error} compact/> : null }
}

export function NewEnvironment({items,close}: {items:Environment[];close:Finish}) {
  const { api } = usePortal()
  const [name,setName] = useState('')
  const [id,setId] = useState('')
  const [series,setSeries] = useState('cpu-dev')
  const [description,setDescription] = useState('')
  const change = useEnvironmentChange(close)
  const duplicate = items.some(row=>row.environment_id === id.trim())
  const idValid = codePattern.test(id.trim())
  const tooLong = new TextEncoder().encode(name.trim()).length > 200
  const blocked = !name.trim() || tooLong || !idValid || duplicate || change.busy
  function submit() {
    if (blocked) return
    void change.save(async () => {
      const result = await r15Client(api).adminCreateEnvironment({
        environment_id:id.trim(),name:name.trim(),series,description:description.trim() || undefined,
      },crypto.randomUUID())
      return result.environment_id===id.trim()
    },'已创建环境“'+name.trim()+'”')
  }

  return <Modal title="新建环境" onClose={change.cancel} footer={<>
    <button className="btn btn-ghost" onClick={change.cancel} disabled={change.busy}>取消</button>
    <button className="btn btn-primary" onClick={submit} disabled={blocked}>创建环境</button>
  </>}>
    <div className="decision-body">
      <Field label="环境名称" required>
        <input maxLength={200} value={name} onChange={e=>setName(e.target.value)} disabled={change.busy}/>
      </Field>
      {tooLong && <span className="decision-error" role="alert">名称太长，请缩短后重试</span>}
      <Field label="环境 ID" required hint="用小写字母开头，可含数字和短横线，共 3 至 64 个字符">
        <input value={id} onChange={e=>setId(e.target.value)} disabled={change.busy} maxLength={64} spellCheck={false}/>
      </Field>
      {duplicate && <p className="decision-error" role="alert">这个环境 ID 已被使用</p>}
      {!idValid && !!id && <p className="decision-error" role="alert">请检查环境 ID 的长度和格式</p>}
      <Field label="系列" required>
        <select value={series} onChange={e=>setSeries(e.target.value)} disabled={change.busy}>
          <option value="cpu-dev">CPU 开发</option>
          <option value="cuda-dev">CUDA 开发</option>
          <option value="pytorch-gpu">PyTorch GPU</option>
        </select>
      </Field>
      <Field label="说明"><input value={description} disabled={change.busy} onChange={e=>setDescription(e.target.value)}/></Field>
      {change.failure}
    </div>
  </Modal>
}

type Fields = 'version_label' | 'image_ref' | 'python_version' | 'cuda_version' | 'pytorch_version' |
  'ide_version' | 'build_evidence' | 'verification_evidence'

export function RegisterVersion({env,close}: {env:Environment;close:Finish}) {
  const { api } = usePortal()
  const types = useGPUTypes()
  const [values,setValues] = useState<Partial<Record<Fields,string>>>({})
  const [version,setVersion] = useState('')
  const [template,setTemplate] = useState<VersionBinding>()
  const [checking,setChecking] = useState(false)
  const [lookupError,setLookupError] = useState('')
  const [choice,setChoice] = useState('')
  const [cards,setCards] = useState(0)
  const [typeId,setTypeId] = useState('')
  const pending = useRef<AbortController>()
  useEffect(()=>()=>pending.current?.abort(),[])
  const change = useEnvironmentChange(close)
  const label = values.version_label?.trim() || ''
  const image = values.image_ref?.trim() || ''
  const selectedType = types.get(typeId)
  const duplicate = (env.versions ?? []).some(v=>v.version_label===label)
  const gpu = cards>0
  const blocked = change.busy || checking || !template || template.versionId!==version.trim().toLowerCase() ||
    !template.environments.includes(choice) || !template.counts.includes(cards) ||
    (gpu && !['standard','premium'].includes(selectedType?.tier || '')) ||
    !validImage(image) || duplicate || !labelPattern.test(label) || !values.build_evidence?.trim() || !values.verification_evidence?.trim()

  async function checkVersion() {
    pending.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    setChecking(true)
    setTemplate(undefined)
    setLookupError('')
    try {
      const result = await lookupVersionBinding(version.trim().toLowerCase(),controller.signal)
      if (controller.signal.aborted) return
      setTemplate(result)
      const options = result.environments
      const recent = (env.versions ?? []).flatMap(v=>v.creation_options || [])
        .find(o=>o.template_slug===result.slug && options.includes(o.coder_environment_value))
      setChoice(options.includes(env.environment_id) ? env.environment_id :
        options.length === 1 ? options[0]! : recent?.coder_environment_value || '')
      const max = Math.max(...result.counts)
      setCards(env.series === 'cpu-dev' && result.counts.includes(0) ? 0 : max)
      setTypeId(recent?.gpu_type_ids?.length===1 ? recent.gpu_type_ids[0]! : '')
    } catch (error) {
      if (!controller.signal.aborted) setLookupError(actionError(error))
    } finally {
      if (!controller.signal.aborted) setChecking(false)
    }
  }
  function submit() {
    if (blocked || !template) return
    const mapping:CreationOption = {
      pool:!gpu ? 'cpu' : selectedType?.tier==='premium' ? 'gpu-premium' : 'gpu-standard',
      template_slug:template.slug, coder_environment_value:choice, max_gpu_cards:cards, gpu_type_ids:gpu ? [typeId] : [],
    }
    const fields=Object.fromEntries(Object.entries(values).map(([key,value])=>[key,value.trim()]).filter(([,value])=>value))
    void change.save(async () => {
      const v = await r15Client(api).adminCreateVersion(env.environment_id, {
        ...fields, coder_template_id:template.templateId, coder_template_version_id:template.versionId, creation_options:[mapping],
      },crypto.randomUUID())
      return v.environment_id===env.environment_id && v.version_label===label && v.status==='draft'
    },'已登记 '+env.name+' · '+label+'，等待发布')
  }

  const field=(name:Fields,title:string,required=false,placeholder?:string) => <Field label={title} required={required}>
    <input disabled={change.busy} value={values[name] ?? ''} placeholder={placeholder} spellCheck={false}
      onChange={e=>setValues({...values,[name]:e.target.value})}/>
  </Field>
  return <Modal title="登记新版本" description={env.name} onClose={change.cancel} footer={<>
    <button className="btn btn-ghost" disabled={change.busy} onClick={change.cancel}>取消</button>
    <button className="btn btn-primary" disabled={blocked} onClick={submit}>登记版本</button>
  </>}>
    <div className="decision-body">
      {field('version_label','版本标签',true,'2026.12-r1')}
      {duplicate && <p role="alert" className="decision-error">已存在同名版本</p>}
      {!!label && !labelPattern.test(label) && <p role="alert" className="decision-error">以字母或数字开头，可含点、下划线和短横线，最多 64 个字符</p>}
      {field('image_ref','镜像完整地址',true,'仓库/镜像@sha256:…')}
      {image && !validImage(image) && <p role="alert" className="decision-error">请使用包含完整 SHA-256 摘要的固定镜像地址</p>}
      <div className="binding-lookup">
        <Field label="Coder 模板版本 ID" required>
          <input disabled={change.busy} spellCheck={false} value={version} onChange={e=>{
            pending.current?.abort()
            setChecking(false)
            setVersion(e.target.value)
            setTemplate(undefined)
            setLookupError('')
          }}/>
        </Field>
        <button type="button" className="btn btn-secondary" disabled={!version.trim() || checking || change.busy}
          onClick={checkVersion}>{checking ? '读取中…' : '核对模板'}</button>
      </div>
      {lookupError && <p role="alert" className="decision-error">{lookupError}</p>}
      {template && <div className="decision-limit">
        <strong>{template.slug} · {template.current ? '当前模板版本' : '尚未启用的模板版本'}</strong>
        <div className="form-grid">
          <Field label="环境参数" required>
            <select disabled={change.busy} value={choice} onChange={e=>setChoice(e.target.value)}>
              <option value="">选择环境</option>
              {template.environments.map(env=><option key={env}>{env}</option>)}
            </select>
          </Field>
          <Field label="最多使用显卡" required>
            <select disabled={change.busy} value={cards} onChange={e=>setCards(Number(e.target.value))}>
              {template.counts.map(n=><option key={n} value={n}>{n ? n+' 张' : '仅 CPU'}</option>)}
            </select>
          </Field>
          {gpu && <Field label="显卡型号" required>
            <select disabled={change.busy} value={typeId} onChange={e=>setTypeId(e.target.value)}>
              <option value="">选择型号</option>
              {Array.from(types.values()).filter(t=>t.tier==='standard' || t.tier==='premium')
                .map(t=><option key={t.type_id} value={t.type_id}>{t.product_name}</option>)}
            </select>
          </Field>}
        </div>
      </div>}
      <details className="optional-tools">
        <summary>软件版本（选填）</summary>
        <div className="form-grid">
          {field('python_version','Python')}{field('pytorch_version','PyTorch')}
          {field('cuda_version','CUDA')}{field('ide_version','开发工具')}
        </div>
      </details>
      {field('build_evidence','构建记录',true)}
      {field('verification_evidence','启动验证记录',true)}
      <p className="muted small">登记后版本内容固定，发布需另行确认。</p>
      {change.failure}
    </div>
  </Modal>
}
