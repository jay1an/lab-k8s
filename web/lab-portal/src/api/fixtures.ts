// This entry is loaded only by the development and review builds.
// Each preview gets an independent set of synthetic accounts and IDs.
import type { PortalApi } from './client'
import type { Persona, ResourceScenario } from './index'
import { previewEnvironments } from './previewEnvironments'
import { accountApi } from './preview/accounts'
import { approvalApi } from './preview/approvals'
import { imageApi } from './preview/images'
import { workspaceApi } from './preview/workspaces'
import { buildState } from './preview/state'
import { UUID } from './preview/shared'

export type { Persona } from './index'

export function createFixtureApi(persona: Persona, scenario: ResourceScenario = 'fresh'): PortalApi {
  const state = buildState(persona)
  let sequence = 0
  const nextId = (): string => UUID(`f${String(++sequence).padStart(4, '0')}`)

  return {
    mode: 'fixture',
    ...previewEnvironments,
    ...accountApi(state, nextId),
    ...approvalApi(state, nextId),
    ...imageApi(state),
    ...workspaceApi(state, scenario),
  }
}
