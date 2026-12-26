import { useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, RefreshCw } from 'lucide-react'
import { Alert, ErrorState, Field, Modal, PageHeader, Skeleton } from '../components/ui'
import { EnvironmentRequest } from '../components/EnvironmentRequest'
import { useAsync } from '../hooks/useAsync'
import { r15Client } from '../api/r15-adapter'
import type { ImageRequest } from '../api/environments'
import { ApiError } from '../api/client'
import { copy } from '../i18n/zh'
import { purposeLimit, textLimit } from '../lib/applications'
import { usePortal } from '../portal/PortalProvider'
import { parseImagePackages } from '../lib/image_request_packages'
import './overview.css'
import './setup.css'
import './application.css'

const labels = copy.environments

export function ImageRequestPage() {
  const { me } = usePortal()
  const [search] = useSearchParams()
  const preset = search.get('environment') ?? search.get('environment_id') ?? search.get('related_environment_id') ?? ''
  return <EnvironmentForm key={JSON.stringify([me?.subject.coder_user_id,preset])} preset={preset} />
}

function EnvironmentForm({ preset }: {preset:string}) {
  const { api, env, me } = usePortal()
  const client = r15Client(api)
  const owner = me?.subject.coder_user_id
  const fixture = env.mode === 'fixture'
  const [purpose, setPurpose] = useState('')
  const [software, setSoftware] = useState('')
  const [manual, setManual] = useState('')
  const [choice, setChoice] = useState<string>()
  const [gpu, setGpu] = useState(false)
  const [nvcc, setNvcc] = useState(false)
  const [notes, setNotes] = useState('')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [cancel, setCancel] = useState<ImageRequest>()
  const [failure, setFailure] = useState<unknown>()
  const inFlight = useRef(false)
  const attempt = useRef<{body:string;key:string}>()
  const requests = useAsync(() => fixture ? Promise.resolve({items:[]}) : client.listMyImageRequests(), [api,fixture,owner])
  const catalog = useAsync(() => fixture ? Promise.resolve({items:[]}) : client.listEnvironments(), [api,fixture])
  const bases = (catalog.data?.items ?? []).filter(item => item.versions.some(version => version.status === 'published'))
  const selected = choice ?? (preset || bases[0]?.environment_id)
  const option = bases.find(item => item.environment_id === selected)
  const base = bases.length ? option?.environment_id : manual.trim()
  const parsed = useMemo(() => parseImagePackages(software), [software])
  const rows = (requests.data?.items ?? []).filter(row => !row.requester_id || row.requester_id === owner)
  const submit = async () => {
    if (inFlight.current) return
    const text = purpose.trim() + (notes.trim() ? '\n\n' + labels.notes + '　' + notes.trim() : '')
    if (!purpose.trim() || !software.trim() || !base) {
      setError(new Error(!base ? labels.baseRequired : labels.required))
      return
    }
    if (parsed.error) return
    if (textLimit(text, purposeLimit).excess) {
      setError(new Error('用途和补充说明合计不能超过 ' + purposeLimit + ' 个字符。'))
      return
    }
    if (fixture) {
      setError(new Error(labels.pendingSubmit))
      return
    }
    inFlight.current = true
    setBusy(true)
    setError(null)
    setNotice('')
    try {
      const payload = {
        purpose:text, base_environment:base, packages:parsed.packages, gpu_required:gpu, nvcc_required:nvcc,
        ...(option ? {related_environment_id:option.environment_id} : {}),
      }
      const body = JSON.stringify(payload)
      if (body !== attempt.current?.body) attempt.current = { body, key:crypto.randomUUID() }
      await client.createImageRequest(payload, attempt.current.key)
      attempt.current = undefined
      setPurpose('')
      setSoftware('')
      setNotes('')
      setManual('')
      setGpu(false)
      setNvcc(false)
      setNotice('需求已提交，等待管理员审核')
      requests.reload()
    } catch (reason) {
      setError(reason)
    } finally {
      inFlight.current = false
      setBusy(false)
    }
  }
  const withdraw = async () => {
    if (!cancel || inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setFailure(null)
    try {
      const result = await client.cancelImageRequest(cancel.request_id,'申请人取消',crypto.randomUUID())
      if (result.request_id !== cancel.request_id || result.status !== 'cancelled') throw new Error('未确认取消结果')
      setCancel(undefined)
      setNotice('已取消该需求')
    } catch (err) {
      setFailure(err)
    } finally {
      inFlight.current = false
      setBusy(false)
      requests.reload()
    }
  }
  return <div className="setup application">
    <Link className="setup-back" to="/environments"><ChevronLeft />环境目录</Link>
    <PageHeader title={labels.requestTitle} />
    <div className="desk-col">
      <form className="desk-panel setup-form" noValidate onSubmit={event=>{event.preventDefault();void submit()}}
        onChange={()=>{setNotice('');setError(null)}}>
        {notice && <Alert tone="success" title={notice} />}
        <fieldset disabled={busy}>
          <Field label={labels.base} required>
            {bases.length ? <select value={option?.environment_id ?? ''} onChange={event=>setChoice(event.target.value)}>
              {!option && <option value="" disabled>原环境不可用，请重新选择</option>}
              {bases.map(item=><option key={item.environment_id} value={item.environment_id}>{item.name}</option>)}
            </select> : <input value={manual} onChange={event=>setManual(event.target.value)} maxLength={200}
              disabled={catalog.loading} placeholder={catalog.loading ? '正在读取目录…' : '填写基础环境名称'} />}
          </Field>
          <Field label={labels.purpose} required>
            <input value={purpose} onChange={event=>setPurpose(event.target.value)} maxLength={500} placeholder="例如，复现实验所需的运行环境" />
          </Field>
          <Field label={labels.software} required>
            <textarea value={software} onChange={event=>setSoftware(event.target.value)} rows={3} spellCheck={false}
              placeholder={'numpy==1.26.4\npandas'} aria-invalid={!!parsed.error} />
            {parsed.error && <span className="field-error" role="alert">{parsed.error}</span>}
          </Field>
          <div className="environment-flags">
            <label><input type="checkbox" checked={gpu} onChange={event=>setGpu(event.target.checked)} />{labels.gpuNeed}</label>
            <label><input type="checkbox" checked={nvcc} onChange={event=>setNvcc(event.target.checked)} />需要 CUDA 编译器（nvcc）</label>
          </div>
          <Field label={labels.notes}>
            <textarea value={notes} onChange={event=>setNotes(event.target.value)} maxLength={1000} rows={2} />
          </Field>
        </fieldset>
        {error ? error instanceof ApiError ? <ErrorState error={error} compact /> :
          <span className="field-error" role="alert">{error instanceof Error ? error.message : '提交失败'}</span> : null}
        <div className="application-actions">
          <Link className="btn btn-ghost" to="/environments">{copy.common.cancel}</Link>
          <button type="submit" className="btn btn-primary" disabled={busy || catalog.loading}>{busy ? labels.submitting : labels.submit}</button>
        </div>
      </form>
      {(!requests.data || requests.error || rows.length > 0) ? <section className="desk-panel env-requests">
        <header><h2>{labels.myRequestsTitle}</h2>
          <button className="btn btn-ghost icon-button" aria-label="刷新需求" onClick={requests.reload} disabled={busy || requests.loading}><RefreshCw /></button>
        </header>
        {requests.loading && !requests.data && <Skeleton lines={3} />}
        {requests.error ? <ErrorState error={requests.error} onRetry={requests.reload} /> : rows.map(item =>
          <EnvironmentRequest key={item.request_id} item={item} catalog={catalog.data?.items ?? []}
            actions={item.status === 'pending' && <button type="button" className="btn btn-small btn-secondary" disabled={busy || requests.loading}
              onClick={()=>{setFailure(null); setNotice(''); setCancel(item)}}>{labels.cancel}</button>} />)}
      </section> : null}
    </div>
    {cancel && <Modal title="取消这条环境需求？" onClose={()=>{if(!busy)setCancel(undefined)}}
      footer={<>
        <button type="button" className="btn btn-ghost" onClick={()=>setCancel(undefined)} disabled={busy}>保留需求</button>
        <button type="button" className="btn btn-danger" onClick={withdraw}
          disabled={busy || requests.loading || !!requests.error || !rows.some(row=>row.request_id===cancel.request_id && row.status==='pending')}>
          确认取消
        </button>
      </>}>
      <p>{cancel.purpose}</p>
      {failure ? <ErrorState error={failure} compact /> : null}
    </Modal>}
  </div>
}
