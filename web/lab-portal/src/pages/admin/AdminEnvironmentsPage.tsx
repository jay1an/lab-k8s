import { useState } from 'react'
import { ChevronDown, Cpu, Gpu, Plus, RefreshCw } from 'lucide-react'
import { Alert, EmptyState, ErrorState, Field, Modal, PageHeader, Pill, Skeleton, type Tone } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { usePortal } from '../../portal/PortalProvider'
import { r15Client } from '../../api/r15-adapter'
import type { Environment, EnvironmentVersion, EnvironmentVersionStatus, WorkspaceImage } from '../../api/environments'
import { currentBuild, tools, useOfficialImages } from '../../hooks/useOfficialImages'
import { useActivityRefresh } from '../../components/ActivityList'
import { formatDateTime } from '../../lib/format'
import { refreshPortalData } from '../../lib/refresh'
import { NewEnvironment, RegisterVersion, publicationReady, useEnvironmentChange } from './EnvironmentEditor'
import '../overview.css'
import './admin.css'

const states:Record<EnvironmentVersionStatus,[string,Tone]> = {
  draft:['草稿','neutral'],testing:['测试中','info'],published:['已发布','success'],
  deprecated:['已弃用','warning'],revoked:['已撤销','danger'],
}
const names = {publish:'发布',deprecated:'弃用',revoked:'撤销'}
type Action = keyof typeof names
type Target = {env:Environment;version:EnvironmentVersion;action:Action}
const active = (v:EnvironmentVersion,list:WorkspaceImage[]) => list.some(img=>currentBuild(v,img))

function ChangeStatus({target,current,live,close}:{
  target: Target
  current: boolean
  live: boolean
  close: (message?:string)=>void
}) {
  const {api} = usePortal()
  const change = useEnvironmentChange(close)
  const [reason,setReason] = useState('')
  const {env,version,action} = target
  const text = names[action]
  const blocked = !current || change.busy || !reason.trim()
  function submit() {
    if (blocked) return
    const client = r15Client(api)
    const key = crypto.randomUUID()
    void change.save(async()=>{
      const v = action==='publish'
        ? await client.adminPublish(env.environment_id,version.version_id,reason.trim(),key)
        : await client.adminStatus(env.environment_id,version.version_id,action,reason.trim(),key)
      return v.environment_id===env.environment_id && v.version_id===version.version_id &&
        v.status===(action==='publish' ? 'published' : action)
    },'已'+text+' '+env.name+' · '+version.version_label)
  }
  return <Modal title={text+'版本'} description={env.name+' · '+version.version_label} onClose={change.cancel} footer={<>
    <button className="btn btn-ghost" onClick={change.cancel} disabled={change.busy}>取消</button>
    <button className={action==='publish' ? 'btn btn-primary' : 'btn btn-danger'} disabled={blocked}
      onClick={submit}>{change.busy ? '处理中…' : '确认'+text}</button>
  </>}>
    <div className="decision-body">
      {!current && <Alert tone="warning" title="版本状态已变化">请返回列表重新查看。</Alert>}
      {action==='publish' ? <p>发布后，系统会核对当前模板和镜像，再决定是否显示创建入口。</p>
        : <Alert tone="warning" title={live ? '当前创建入口正在使用这个版本' : '修改版本状态'}>
          {live ? '此操作会影响新建和重启。' : ''}运行中的工作区会继续运行。{action==='revoked' ? '撤销后不能重新发布此版本。' : '弃用后不能恢复为已发布。'}
        </Alert>}
      {version.image_ref && <p className="mono small decision-purpose">{version.image_ref}</p>}
      <Field label="操作理由" required>
        <textarea value={reason} onChange={e=>setReason(e.target.value)} rows={3} maxLength={2000} disabled={change.busy}/>
      </Field>
      {change.failure}
    </div>
  </Modal>
}

function Release({v,live,choose}:{v:EnvironmentVersion;live:boolean;choose:(action:Action)=>void}) {
  const [status,tone] = states[v.status] ?? ['状态未知','neutral']
  const canPublish = v.status==='draft' || v.status==='testing'
  const details = [
    ['发布时间',v.published_at && formatDateTime(v.published_at)], ['环境 ID',v.environment_id], ['版本 ID',v.version_id],
    ['镜像',v.image_ref], ['模板 ID',v.coder_template_id], ['模板版本',v.coder_template_version_id],
    ['构建记录',v.build_evidence], ['启动验证',v.verification_evidence], ['变更说明',v.status_reason],
  ].filter(([,value])=>value)
  return <details className="release">
    <summary>
      <strong>{v.version_label}</strong>
      <span className="release-tools">{tools(v) || (v.published_at ? formatDateTime(v.published_at) : '')}</span>
      <Pill tone={live ? 'info' : tone}>{live ? '当前可创建' : status}</Pill>
      <ChevronDown aria-hidden="true"/>
    </summary>
    <div className="release-body">
      <dl className="audit-info">
        {details.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}
        {v.creation_options?.map(o=><div key={o.template_slug+'/'+o.pool}>
          <dt>环境入口</dt><dd>{o.template_slug} · {o.coder_environment_value}{o.max_gpu_cards ? ' · 最多 '+o.max_gpu_cards+' 张卡' : ''}</dd>
        </div>)}
      </dl>
      {canPublish && !publicationReady(v) && <p className="muted small">发布资料不完整，请核对镜像、模板和验证记录后重新登记。</p>}
      <div className="review-actions">
        {canPublish && publicationReady(v) && <button className="btn btn-small btn-primary" onClick={()=>choose('publish')}>发布</button>}
        {v.status==='published' && <button className="btn btn-small btn-secondary" onClick={()=>choose('deprecated')}>弃用</button>}
        {(v.status==='published' || v.status==='deprecated') &&
          <button className="btn btn-small btn-ghost" onClick={()=>choose('revoked')}>撤销</button>}
      </div>
    </div>
  </details>
}

export function AdminEnvironmentsPage() {
  const {api,me} = usePortal()
  const owner=me?.subject.coder_user_id
  const query = useAsync(()=>r15Client(api).adminListEnvironments(),[api,owner],owner)
  const images = useOfficialImages()
  useActivityRefresh(query.reload)
  useActivityRefresh(images.reload)
  const [create,setCreate] = useState(false)
  const [register,setRegister] = useState<string>()
  const [target,setTarget] = useState<Target>()
  const [notice,setNotice] = useState('')
  const rows = query.error ? [] : query.data?.items ?? []
  const currentImages = !images.error && images.data ? images.data : []
  const lookup = (id:string) => rows.find(item=>item.environment_id===id)
  const selected = register && lookup(register)
  function close(message?:string) {
    setCreate(false)
    setRegister(undefined)
    setTarget(undefined)
    if (message) {
      setNotice(message)
      refreshPortalData()
    }
  }
  return <div className="desk manage">
    <PageHeader title="环境与版本" actions={<>
      <button className="btn btn-ghost" onClick={refreshPortalData}><RefreshCw/>刷新</button>
      <button className="btn btn-primary" onClick={()=>{setNotice('');setCreate(true)}} disabled={!query.data || !!query.error}>
        <Plus/>新建环境
      </button>
    </>}/>
    {notice && <Alert tone="success" title={notice}/>}
    {query.loading && !query.data && <Skeleton lines={4}/>}
    {query.error ? <ErrorState error={query.error} onRetry={query.reload}/> : null}
    {images.error ? <ErrorState compact error={images.error} onRetry={images.reload}/> : null}
    {!query.error && query.data && !rows.length && <EmptyState title="还没有环境"/>}
    <div className="release-list">
      {rows.map(env=>{
        const versions = [...(env.versions || [])].sort((a,b)=>String(b.published_at || b.created_at || '').localeCompare(
          String(a.published_at || a.created_at || '')))
        const live = versions.filter(v=>active(v,currentImages))
        const recent = versions.filter(v=>v.status==='draft' || v.status==='testing')
        const history = versions.filter(v=>!recent.includes(v) && !live.includes(v))
        const Icon=env.series==='cpu-dev'?Cpu:Gpu
        const render=(v:EnvironmentVersion)=><Release key={v.version_id} v={v} live={live.includes(v)}
          choose={action=>{setTarget({env,version:v,action});setNotice('')}}/>
        return <article className="desk-panel environment-release" key={env.environment_id}>
          <header>
            <span className="desk-glyph"><Icon/></span>
            <div><h2>{env.name}</h2><p>{versions.length ? versions.length+' 个版本' : env.environment_id}</p></div>
            <button className="btn btn-secondary btn-small" onClick={()=>{setNotice('');setRegister(env.environment_id)}}>
              登记新版本
            </button>
          </header>
          {live.map(render)}
          {recent.map(render)}
          {!versions.length && <p className="muted">还没有登记版本</p>}
          {!!history.length && <details className="release-history">
            <summary>{live.length ? '其他版本' : '已登记版本'} · {history.length}</summary>
            {history.map(render)}
          </details>}
        </article>
      })}
    </div>
    {create && <NewEnvironment items={rows} close={close}/>}
    {selected && <RegisterVersion env={selected} close={close}/>}
    {target && <ChangeStatus target={target} close={close}
      live={active(target.version,currentImages)}
      current={!!lookup(target.env.environment_id)?.versions?.some(v=>v.version_id===target.version.version_id && v.status===target.version.status)}/>}
  </div>
}
