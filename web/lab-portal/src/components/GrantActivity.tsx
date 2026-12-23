import { Cpu, Gpu } from 'lucide-react'
import { grantTone } from './tables'
import { Pill } from './ui'
import { formatSpec } from '../api/client'
import { grantGPUType, gpuRequestLabel } from '../api/gpu'
import { grantTierView, tierLabel } from '../lib/gpu_display'
import { formatDateTime, grantStateLabel } from '../lib/format'
import type { GPUType } from '../api/environments'
import type { Grant, GrantState } from '../api/types'
import { copy } from '../i18n/zh'

export const grantFilters: Array<{ label: string; value: GrantState | 'ALL' }> = [
  { label: copy.requests.filterAll, value: 'ALL' },
  { label: '生效中', value: 'ACTIVE' },
  { label: '待生效', value: 'SCHEDULED' },
  { label: '已过期', value: 'EXPIRED' },
  { label: '已撤销', value: 'REVOKED' },
  { label: '已用尽', value: 'EXHAUSTED' },
]

export function grantSummary(item:Grant) {
  const tier = grantTierView(item)
  return tier ? tierLabel(tier) : formatSpec(item.spec.max_spec)
}

export function grantActive(item:Grant) {
  return item.state === 'ACTIVE' && Date.parse(item.valid_from) <= Date.now() && Date.parse(item.valid_until) > Date.now()
}

export function GrantActivity({item,types,member,children}:{
  item:Grant
  types:Map<string,GPUType>
  member?:React.ReactNode
  children:React.ReactNode
}) {
    const spec = item.spec.max_spec
    const tier = grantTierView(item)
    const gpu = grantGPUType(item)
    const active = grantActive(item)
    return <div className="activity-row access-row">
      <span className="desk-glyph">{item.spec.pool === 'cpu' ? <Cpu/> : <Gpu/>}</span>
      <div className="activity-main">
        {member}
        <h2>{grantSummary(item)}</h2>
        <p>{formatDateTime(item.valid_from)} 至 {formatDateTime(item.valid_until)}</p>
        {gpu && <p>{gpuRequestLabel(gpu, spec.gpu_standard + spec.gpu_premium, types.get(gpu))}</p>}
        {!tier && <p>{copy.grants.uses(item.uses_consumed,item.spec.max_uses)} · {copy.grants.concurrent(item.spec.max_concurrent)}</p>}
        {active && tier?.extra && item.remaining_cards != null && <p>剩余 {item.remaining_cards} 张</p>}
        {item.state==='REVOKED' && item.revoke_reason && <p>{item.revoke_reason}</p>}
      </div>
      <Pill tone={grantTone(item.state)}>{grantStateLabel(item.state)}</Pill>
      <div className="activity-links">
        {children}
      </div>
    </div>
}
