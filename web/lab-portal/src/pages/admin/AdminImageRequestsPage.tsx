import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw } from 'lucide-react'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Section, Skeleton } from '../../components/ui'
import { EnvironmentRequest } from '../../components/EnvironmentRequest'
import { useActivityRefresh } from '../../components/ActivityList'
import { useAsync } from '../../hooks/useAsync'
import { useMemberDirectory } from '../../hooks/useMemberDirectory'
import { currentBuild, useOfficialImages } from '../../hooks/useOfficialImages'
import { r15Client } from '../../api/r15-adapter'
import type { Environment, ImageRequest, ImageRequestStatus } from '../../api/environments'
import { copy } from '../../i18n/zh'
import { usePortal } from '../../portal/PortalProvider'
import { refreshPortalData } from '../../lib/refresh'
import '../application.css'
import './admin.css'

const transitions = {
  approve: ['批准需求', 'approved'],
  reject: ['拒绝需求', 'rejected'],
  building: ['记录开始构建', 'building'],
  testing: ['记录开始测试', 'testing'],
  failed: ['记录失败', 'failed'],
  available: ['交付版本', 'available'],
} as const

type Action = keyof typeof transitions
const actions: Partial<Record<ImageRequestStatus,Action[]>> = {
  pending:['approve','reject'], reviewing:['approve','reject'], approved:['building','failed'],
  building:['testing','failed'], testing:['available','failed'], failed:['building'],
}

function RequestDecision({ item, action, requester, current, catalog, close, reload }: {
  item: ImageRequest
  action: Action
  requester: string
  current: boolean
  catalog: Environment[]
  close: (message?: string)=>void
  reload: () => void
}) {
  const { api } = usePortal()
  const client = r15Client(api)
  const [reason,setReason] = useState('')
  const [delivery,setDelivery] = useState('')
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState<unknown>(null)
  const lock = useRef(false)
  const [title,expected] = transitions[action]
  const images = useOfficialImages()
  const base = catalog.find(env => env.environment_id === item.base_environment)
  const choices = (base?.versions ?? []).filter(v => images.data?.some(img => currentBuild(v,img) &&
    (!item.gpu_required || img.pool !== 'cpu')))
  const delivering = action === 'available'
  const validVersion = !images.error && !images.loading && choices.some(v => v.version_id === delivery)
  const blocked = !current || busy || !reason.trim() || (delivering && !validVersion)

  async function submit() {
    if (lock.current || blocked) return
    lock.current = true
    setBusy(true)
    setError(null)
    try {
      const key = crypto.randomUUID()
      const result = action === 'approve' || action === 'reject'
        ? await client.adminReview(item.request_id,action,reason.trim(),key)
        : await client.adminProgress(item.request_id,action,reason.trim(),delivering ? delivery : null,key)
      if (result.request_id !== item.request_id || result.status !== expected ||
          (delivering && result.delivered_environment_version_id !== delivery)) throw new Error('请刷新列表，核对处理结果')
      close('已更新 ' + requester + ' 的需求')
      refreshPortalData()
    } catch (e) {
      setError(e)
      reload()
      if (delivering) images.reload()
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  return <Modal title={title} description={requester + ' · ' + (base?.name || item.base_environment)}
    onClose={()=>{ if (!lock.current) close() }}
    footer={<>
      <button className="btn btn-ghost" disabled={busy} onClick={()=>close()}>取消</button>
      <button className={'btn ' + (action==='reject' || action==='failed' ? 'btn-danger' : 'btn-primary')}
        onClick={submit} disabled={blocked}>{busy ? '保存中…' : '确认' + title}</button>
    </>}>
    <div className="decision-body">
      <p className="decision-purpose">{item.purpose}</p>
      {!current && <Alert title="需求状态已变化" tone="warning">请返回列表重新查看。</Alert>}
      {delivering && (images.loading ? <Skeleton lines={1}/> : images.error ? <ErrorState compact error={images.error} onRetry={images.reload}/>
        : choices.length ? <Field label="交付版本" required>
          <select disabled={busy} value={validVersion ? delivery : ''} onChange={e=>setDelivery(e.target.value)}>
            <option value="">选择当前可创建的版本</option>
            {choices.map(v=><option key={v.version_id} value={v.version_id}>{v.version_label}</option>)}
          </select>
        </Field> : <Alert tone="warning" title="这个基础环境还没有可交付的版本">
          <Link to="/admin/environments">查看环境与版本</Link>
        </Alert>)}
      <Field label={action==='approve' || action==='reject' ? '审核意见' : '处理说明'} required>
        <textarea value={reason} onChange={e=>setReason(e.target.value)} rows={3} maxLength={2000} disabled={busy}/>
      </Field>
      {error ? <ErrorState error={error} compact/> : null}
    </div>
  </Modal>
}

export function AdminImageRequestsPage() {
  const { api, env, me } = usePortal()
  const client = r15Client(api)
  const owner = me?.subject.coder_user_id
  const members = useMemberDirectory()
  const state = useAsync(async () => env.mode === 'fixture' ? {items:[] as ImageRequest[]} : client.adminListImageRequests(),
    [api,env.mode,owner],owner)
  const catalog = useAsync(async () => env.mode === 'fixture' ? {items:[] as Environment[]} : client.adminListEnvironments(),
    [api,env.mode,owner],owner)
  const [target,setTarget] = useState<{item:ImageRequest; action:Action}>()
  const [notice,setNotice] = useState('')
  useActivityRefresh(state.reload)
  useActivityRefresh(catalog.reload)
  const list = state.error ? [] : state.data?.items ?? []
  const versions = catalog.error ? [] : catalog.data?.items ?? []
  const active = list.filter(item=>actions[item.status])
  const done = list.filter(item=>!actions[item.status])
  function row(item:ImageRequest) {
    return <EnvironmentRequest key={item.request_id} item={item} catalog={versions} requester={members.label(item.requester_id)}
      actions={actions[item.status] && <div className="review-actions">
        {actions[item.status]?.map((action,index) => <button type="button" key={action}
          className={'btn btn-small ' + (index ? 'btn-ghost' : 'btn-primary')}
          onClick={()=>{setNotice(''); setTarget({item,action})}}>
          {item.status === 'failed' ? '记录重新构建' : transitions[action][0]}
        </button>)}
      </div>} />
  }
  return <>
    <PageHeader title={copy.environments.adminTitle} actions={
      <button type="button" className="btn btn-ghost" onClick={refreshPortalData}><RefreshCw/>刷新</button>}/>
    {notice && <Alert tone="success" title={notice}/>}
    {catalog.error ? <ErrorState error={catalog.error} onRetry={catalog.reload} compact/> : null}
    <Section title="待处理" actions={<Link to="/admin/environments">环境与版本</Link>}>
      {state.loading && !state.data && <Skeleton lines={3}/>}
      {state.error ? <ErrorState error={state.error} onRetry={state.reload}/>
        : state.data && !active.length ? <EmptyState title={copy.environments.adminEmpty}/> : active.map(row)}
    </Section>
    {done.length > 0 && <Section title="已结束">{done.map(row)}</Section>}
    {target && <RequestDecision item={target.item} action={target.action} catalog={versions}
      requester={members.label(target.item.requester_id)}
      current={active.some(r=>r.request_id===target.item.request_id && r.status===target.item.status && r.updated_at===target.item.updated_at)}
      close={message=>{ setTarget(undefined); if (message) setNotice(message) }} reload={state.reload} />}
  </>
}
