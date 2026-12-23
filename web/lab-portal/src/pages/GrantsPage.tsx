import { Link } from 'react-router-dom'
import { ArrowUpRight, Cpu, Gpu } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { grantTone } from '../components/tables'
import { Pill } from '../components/ui'
import { ActivityList } from '../components/ActivityList'
import { formatSpec } from '../api/client'
import { grantGPUType, gpuRequestLabel } from '../api/gpu'
import { grantTierView, tierLabel } from '../lib/gpu_display'
import { formatDateTime, grantStateLabel } from '../lib/format'
import { useGPUTypes } from '../hooks/useGPUTypes'
import type { Grant, GrantState } from '../api/types'
import { copy } from '../i18n/zh'

const FILTERS: Array<{ label: string; value: GrantState | 'ALL' }> = [
  { label: copy.requests.filterAll, value: 'ALL' },
  { label: '生效中', value: 'ACTIVE' },
  { label: '待生效', value: 'SCHEDULED' },
  { label: '已过期', value: 'EXPIRED' },
  { label: '已撤销', value: 'REVOKED' },
  { label: '已用尽', value: 'EXHAUSTED' },
]

export function GrantsPage() {
  const { api, me } = usePortal()
  const types = useGPUTypes()
  const row = (item:Grant) => {
    const spec = item.spec.max_spec
    const tier = grantTierView(item)
    const gpu = grantGPUType(item)
    const active = item.state === 'ACTIVE' && Date.parse(item.valid_from) <= Date.now() && Date.parse(item.valid_until) > Date.now()
    const workspace = item.workspace_id
    return <div className="activity-row access-row">
      <span className="desk-glyph">{item.spec.pool === 'cpu' ? <Cpu/> : <Gpu/>}</span>
      <div className="activity-main">
        <h2>{tier ? tierLabel(tier) : formatSpec(spec)}</h2>
        <p>{formatDateTime(item.valid_from)} 至 {formatDateTime(item.valid_until)}</p>
        {gpu && <p>{gpuRequestLabel(gpu, spec.gpu_standard + spec.gpu_premium, types.get(gpu))}</p>}
        {!tier && <p>{copy.grants.uses(item.uses_consumed,item.spec.max_uses)} · {copy.grants.concurrent(item.spec.max_concurrent)}</p>}
        {active && tier?.extra && item.remaining_cards != null && <p>剩余 {item.remaining_cards} 张</p>}
        {item.state==='REVOKED' && item.revoke_reason && <p>{item.revoke_reason}</p>}
      </div>
      <Pill tone={grantTone(item.state)}>{grantStateLabel(item.state)}</Pill>
      <div className="activity-links">
        {item.request_id && <Link to={'/requests/' + item.request_id} state={{fromGrants:true}}>查看申请</Link>}
        {workspace && <Link to={'/workspaces?selected=' + workspace}>查看工作区</Link>}
        {active && !workspace && item.remaining_cards !== 0 && <Link className="btn btn-small btn-secondary"
          to={'/workspaces/new?pool=' + item.spec.pool}>创建工作区<ArrowUpRight /></Link>}
      </div>
    </div>
  }
  return <ActivityList<Grant, GrantState> key={me?.subject.coder_user_id}
    title={copy.grants.title} action={copy.requests.new} filters={FILTERS} group="按状态筛选授权"
    empty="暂无临时授权"
    load={(state,cursor)=>api.listMyGrants({state:state ? [state] : undefined,cursor,limit:12})}
    matches={(item,state)=>item.state === state}
    row={row}/>
}
