// DTO aliases for the R5 read-only extension
// (contracts/portal-resources-access.v1.2.openapi.json). v1.1 stays untouched;
// this generated schema is checked by its own hash/regeneration script.
import type { components } from './resources-schema'

type Schemas = components['schemas']

export type ResourceVector = Schemas['ResourceVector']
export type NodeUsage = Schemas['NodeUsage']
export type SourceStatus = Schemas['SourceStatus']
export type SourceName = keyof Schemas['Sources']
export type Sources = Schemas['Sources']
export interface GPUDetails {
  driver?: string
  driver_cuda?: string
  compute_capability?: string
  temperature_c?: number
  power_w?: number
  power_limit_w?: number
}

export type GPUDevice = Schemas['GPUDevice'] & {
  details?: GPUDetails
  gpu_uuid?: string | null
  workspace_name?: string | null
  assignment_observed_at?: string | null
}
export type ResourceNode = Omit<Schemas['ResourceNode'], 'gpu_devices'> & { gpu_devices: GPUDevice[] }
export type ComputeSummary = Schemas['ComputeSummary']
export type ResourceSnapshot = Omit<Schemas['ResourceSnapshot'], 'nodes'> & { nodes: ResourceNode[] }
export type WorkspaceStatus = Schemas['WorkspaceStatus']
export type WorkspaceSummary = Schemas['WorkspaceSummary'] & {
  spec?: { cpu_millicores: number; memory_bytes: number } | null
  template_outdated?: boolean | null
  template_version_id?: string | null
  base_gpu_cards?: number | null
  extra_gpu_cards?: number | null
  extra_valid_until?: string | null
  extra_state?: 'active' | 'expired' | 'released' | 'reclaiming' | null
  gpu_scope?: 'tier' | 'tier_extra' | null
  gpu_extra_cards?: number | null
  gpu_extra_valid_until?: string | null
}
export type WorkspaceList = Omit<Schemas['WorkspaceList'], 'items'> & { items: WorkspaceSummary[] }
export type Connection = Schemas['Connection']
export type WorkspaceConnections = Schemas['WorkspaceConnections']
export type ConnectionKind = Connection['kind']
export type ConnectionStatus = Connection['status']
export type AccessMode = Connection['access_mode']
export type ReasonCode = NonNullable<Connection['reason_code']>

export interface WorkspaceListParams {
  limit?: number
  cursor?: string | null
}
