import type { components } from './environments-schema'

export interface GPUTierAvailability {
  registered_types?: number
  capacity_known?: boolean
  total?: number | null
  available?: number | null
}
type Schema = components['schemas']
export type GPUType = Schema['GPUType']
export type WorkspaceImage = Schema['WorkspaceImageOption']
export type WorkspaceImagePool = WorkspaceImage['pool']
export type CreationOption = Schema['CreationOption']
export type EnvironmentVersion = Schema['EnvironmentVersion'] & {
  gpu_type_ids?: string[]
  coder_environment_value?: string
  template_slug?: string
}
export type EnvironmentVersionStatus = EnvironmentVersion['status']
export type Environment = Omit<Schema['Environment'], 'versions'> & { versions: EnvironmentVersion[] }
export type ImageRequestStatus = Schema['ImageRequestStatus']
export type ImageRequest = Schema['ImageRequest']
type Flags = 'gpu_required' | 'nvcc_required'
export type ImageRequestCreate = Omit<Schema['ImageRequestCreate'], Flags> &
  Partial<Pick<Schema['ImageRequestCreate'], Flags>>

export interface EnvironmentApi {
  listGPUTypes(): Promise<{ items: GPUType[]; tiers?: Record<string, GPUTierAvailability> }>
  listWorkspaceImages?(): Promise<{ items: WorkspaceImage[] }>
  listEnvironments(): Promise<{ items: Environment[] }>
  getEnvironment(id: string): Promise<Environment | null>
  listMyImageRequests(): Promise<{ items: ImageRequest[] }>
  createImageRequest(body: ImageRequestCreate, idempotencyKey: string): Promise<ImageRequest>
  cancelImageRequest(id: string, reason: string, idempotencyKey: string): Promise<ImageRequest>
  adminListImageRequests(): Promise<{ items: ImageRequest[] }>
  adminReviewImageRequest(
    id: string,
    decision: 'approve' | 'reject',
    reason: string,
    idempotencyKey: string,
  ): Promise<ImageRequest>
  adminProgressImageRequest(
    id: string,
    state: 'building' | 'testing' | 'available' | 'failed',
    reason: string,
    versionId: string | null,
    idempotencyKey: string,
  ): Promise<ImageRequest>
  adminListEnvironments(): Promise<{ items: Environment[] }>
  adminCreateEnvironment(
    body: { environment_id: string; name: string; series: string; description?: string },
    idempotencyKey: string,
  ): Promise<Environment>
  adminCreateEnvironmentVersion(
    environmentId: string,
    body: Record<string, unknown>,
    idempotencyKey: string,
  ): Promise<EnvironmentVersion>
  adminPublishEnvironmentVersion(
    environmentId: string,
    versionId: string,
    reason: string,
    idempotencyKey: string,
  ): Promise<EnvironmentVersion>
  adminSetEnvironmentVersionStatus(
    environmentId: string,
    versionId: string,
    status: 'deprecated' | 'revoked',
    reason: string,
    idempotencyKey: string,
  ): Promise<EnvironmentVersion>
}
