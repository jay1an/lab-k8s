import type { ResourceTemplate, TemplateSpec } from '../api/resourceTemplates'
import type { StudentProfile } from '../api/studentSetup'
import { usePortal } from '../portal/PortalProvider'
import { useAsync } from './useAsync'

export function useResourceTemplates(enabled = true) {
  const { api, me } = usePortal()
  return useAsync<ResourceTemplate[]>(
    async () => (enabled && api.resourceTemplates ? api.resourceTemplates.list() : []),
    [api, enabled],
    me?.subject.coder_user_id,
    { clearOnError: true },
  )
}

export function capacityText(t: StudentProfile | TemplateSpec) {
  return [
    t.cores + ' 核 CPU',
    t.memory_gib + ' GiB 内存',
    t.home_gib + ' GiB 个人盘',
    t.workspaces + ' 个工作区',
  ].join(' · ')
}
