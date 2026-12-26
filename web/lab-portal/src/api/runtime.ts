import type { components } from './storage-schema'

type Schema = components['schemas']

export type RuntimeStatus = Schema['RuntimeStatus']
export type RuntimeGPU = Schema['RuntimeGPU']
// Older adapters identify an owner explicitly. Retain the cross-check
// when present even though the current endpoint scopes the result itself.
export type WorkspaceRuntimeUsage = Schema['WorkspaceRuntimeUsage'] & { owner_id?: string }
