import { Link } from 'react-router-dom'
import type { Environment, ImageRequest, ImageRequestStatus } from '../api/environments'
import { Pill, type Tone } from './ui'
import { formatDateTime } from '../lib/format'

const labels: Record<ImageRequestStatus, [string, Tone]> = {
  pending:['待审核','warning'], reviewing:['审核中','info'], approved:['已批准','info'],
  rejected:['已拒绝','danger'], building:['构建中','info'], testing:['测试中','info'],
  available:['已交付','success'], failed:['未完成','danger'], cancelled:['已取消','neutral'],
}

export function EnvironmentRequestStatus({status}:{status:ImageRequestStatus}) {
  const [title,tone] = labels[status] ?? ['状态未知','neutral']
  return <Pill tone={tone}>{title}</Pill>
}

export function EnvironmentRequest({item, catalog, actions, requester}: {
  item:ImageRequest
  catalog:Environment[]
  requester?:string
  actions?:React.ReactNode
}) {
  const name = catalog.find(env => env.environment_id === item.base_environment)?.name
  const base = name ?? (/^[0-9a-f-]{36}$/i.test(item.base_environment) ? '原基础环境' : item.base_environment)
  const delivery = item.delivered_environment_version_id && catalog.flatMap(env => env.versions.map(version => ({env,version})))
    .find(entry => entry.version.version_id === item.delivered_environment_version_id)
  const [purpose,...notes] = item.purpose.split('\n')
  return <article className="env-request-item">
    <header><h3>{purpose}</h3><EnvironmentRequestStatus status={item.status} /></header>
    <p className="muted small">{[requester,base,item.gpu_required && 'GPU',item.nvcc_required && 'nvcc',
      item.created_at && formatDateTime(item.created_at)].filter(Boolean).join(' · ')}</p>
    {notes.length > 0 && <p>{notes.join('\n').trim()}</p>}
    {item.packages?.length > 0 && <ul>
      {item.packages.map((pkg,index) => <li key={index}>{pkg.name}{pkg.version && ' ' + pkg.version}</li>)}
    </ul>}
    {!!item.reference_urls?.length && <details>
      <summary>参考资料 · {item.reference_urls.length}</summary>
      {item.reference_urls.map((url,index) => <p key={index}>{url}</p>)}
    </details>}
    {item.admin_reason && <p>审核意见　{item.admin_reason}</p>}
    {item.status === 'available' && <Link to={delivery ? '/environments/'+encodeURIComponent(delivery.env.environment_id) : '/environments'}>
      {delivery ? delivery.env.name + ' · ' + delivery.version.version_label : '查看环境目录'}</Link>}
    {actions}
  </article>
}
