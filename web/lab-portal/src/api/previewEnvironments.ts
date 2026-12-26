import { ApiError } from './transport'
import type { EnvironmentApi } from './environments'

// Published workspace choices are supplied by the persona fixture. There
// is no deployment backend in preview, even for the admin persona.
async function unavailable(): Promise<never> {
  throw new ApiError({ status: 501, code: 'UNAVAILABLE', message: 'Preview has no publication service.' })
}

const empty = async () => ({ items: [] })

export const previewEnvironments = {
  getEnvironment: async () => null,
  listEnvironments: empty,
  listMyImageRequests: empty,
  adminListImageRequests: empty,
  adminListEnvironments: empty,
  createImageRequest: unavailable,
  cancelImageRequest: unavailable,
  adminReviewImageRequest: unavailable,
  adminProgressImageRequest: unavailable,
  adminCreateEnvironment: unavailable,
  adminCreateEnvironmentVersion: unavailable,
  adminPublishEnvironmentVersion: unavailable,
  adminSetEnvironmentVersionStatus: unavailable,
} satisfies Omit<EnvironmentApi, 'listGPUTypes' | 'listWorkspaceImages'>
