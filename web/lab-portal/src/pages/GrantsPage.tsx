import { Link } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import { usePortal } from '../portal/PortalProvider'
import { useWorkspaceReturn } from '../portal/WorkspaceDraft'
import { useTrainingAccess } from '../portal/TrainingAccess'
import { canUseTrainingGrant, grantTaskLink } from '../lib/trainingCapacity'
import { ActivityList } from '../components/ActivityList'
import { GrantActivity, grantFilters, grantActive } from '../components/GrantActivity'
import { useGPUTypes } from '../hooks/useGPUTypes'
import type { Grant, GrantState } from '../api/types'
import { copy } from '../i18n/zh'

export function GrantsPage() {
  const { api, me } = usePortal()
  const types = useGPUTypes()
  const training = useTrainingAccess()
  const setup = useWorkspaceReturn()
  const row = (item:Grant) => {
    const workspace = item.workspace_id
    return <GrantActivity item={item} types={types}>
        {item.request_id && <Link to={'/requests/' + item.request_id} state={{fromGrants:true}}>查看申请</Link>}
        {workspace && <Link to={'/workspaces?selected=' + workspace}>查看工作区</Link>}
        {me && training.enabled && !training.error && canUseTrainingGrant(me,item) &&
          <Link className="btn btn-small btn-primary" {...grantTaskLink(item)}>新建 GPU 任务</Link>}
        {grantActive(item) && item.spec.gpu_scope !== "training" && !workspace && item.remaining_cards !== 0 && <Link className="btn btn-small btn-secondary"
          {...(setup?.fields.pool === item.spec.pool ? setup.link : { to: '/workspaces/new?pool=' + item.spec.pool })}>
          {setup?.fields.pool === item.spec.pool ? '继续创建工作区' : '创建工作区'}<ArrowUpRight /></Link>}
    </GrantActivity>
  }
  return <ActivityList<Grant, GrantState> key={me?.subject.coder_user_id}
    title={copy.grants.title} action={copy.requests.new} filters={grantFilters} group="按状态筛选授权"
    empty="暂无临时授权"
    load={(state,cursor)=>api.listMyGrants({state:state ? [state] : undefined,cursor,limit:12})}
    matches={(item,state)=>item.state === state}
    row={row}/>
}
