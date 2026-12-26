import type { components } from './resources-schema'

type Schemas = components['schemas']

export type ResourceVector = Schemas['ResourceVector']
export type NodeUsage = Schemas['NodeUsage']
export type SourceStatus = Schemas['SourceStatus']
export type SourceName = keyof Schemas['Sources']
export type Sources = Schemas['Sources']
export type GPUDetails = Schemas['GPUDetails']
export type GPUDevice = Schemas['GPUDevice']
export type ResourceNode = Schemas['ResourceNode']
export type ComputeSummary = Schemas['ComputeSummary']
export type ResourceSnapshot = Schemas['ResourceSnapshot']
export type WorkspaceStatus = Schemas['WorkspaceStatus']

// Compatibility fields emitted by older resource adapters.
export type WorkspaceSummary = Schemas['WorkspaceSummary'] & {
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
