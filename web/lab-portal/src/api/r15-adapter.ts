import type { PortalApi } from "./client";
import { environmentsApi } from "./environments";
import type { ImageRequestCreate } from "./environments";

// Real LiveApi has unified CSRF/401 lifecycle. The legacy fetch module remains
// only as a compatibility fallback for older mocked clients/tests.
export function r15Client(api: PortalApi) {
  return {
    listGPUTypes: () => api.listGPUTypes?.() ?? environmentsApi.listGPUTypes(),
    listWorkspaceImages: () => api.listWorkspaceImages?.() ?? Promise.resolve(null),
    listEnvironments: () => api.listEnvironments?.() ?? environmentsApi.listEnvironments(),
    getEnvironment: (id: string) => api.getEnvironment?.(id) ?? environmentsApi.getEnvironment(id),
    listMyImageRequests: () => api.listMyImageRequests?.() ?? environmentsApi.listMyImageRequests(),
    createImageRequest: (body: ImageRequestCreate, key: string) => api.createImageRequest?.(body, key) ?? environmentsApi.createImageRequest(body, key),
    cancelImageRequest: (id: string, reason: string, key: string) => api.cancelImageRequest?.(id, reason, key) ?? environmentsApi.cancelImageRequest(id, reason, key),
    adminListImageRequests: () => api.adminListImageRequests?.() ?? environmentsApi.adminListImageRequests(),
    adminListEnvironments: () => api.adminListEnvironments?.() ?? environmentsApi.adminListEnvironments(),
    adminReview: (id: string, decision: "approve" | "reject", reason: string, key: string) => api.adminReviewImageRequest?.(id, decision, reason, key) ?? environmentsApi.adminReview(id, decision, reason, key),
    adminProgress: (id: string, state: "building" | "testing" | "available" | "failed", reason: string, versionId: string | null, key: string) => api.adminProgressImageRequest?.(id, state, reason, versionId, key) ?? environmentsApi.adminProgress(id, state, reason, versionId, key),
    adminCreateEnvironment: (body: { environment_id: string; name: string; series: string; description?: string }, key: string) => api.adminCreateEnvironment?.(body, key) ?? environmentsApi.adminCreateEnvironment(body, key),
    adminCreateVersion: (envId: string, body: Record<string, unknown>, key: string) => api.adminCreateEnvironmentVersion?.(envId, body, key) ?? environmentsApi.adminCreateVersion(envId, body, key),
    adminPublish: (envId: string, versionId: string, reason: string, key: string) => api.adminPublishEnvironmentVersion?.(envId, versionId, reason, key) ?? environmentsApi.adminPublish(envId, versionId, reason, key),
    adminStatus: (envId: string, versionId: string, status: "deprecated" | "revoked", reason: string, key: string) => api.adminSetEnvironmentVersionStatus?.(envId, versionId, status, reason, key) ?? environmentsApi.adminStatus(envId, versionId, status, reason, key),
  };
}
