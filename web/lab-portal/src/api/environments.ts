import type { components } from "./environments-schema";
import { ApiError } from "./client";
import type { ErrorCode } from "./types";

const BASE = "/api/v2/lab/platform";
let csrf: string | null = null;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body) headers.set("Content-Type", "application/json");
  if (method !== "GET" && method !== "HEAD") {
    if (!csrf) {
      const me = await fetch(`${BASE}/me`, { credentials: "same-origin", cache: "no-store" });
      if (me.ok) csrf = ((await me.json()) as { csrf_token?: string }).csrf_token ?? null;
    }
    if (csrf) headers.set("X-Lab-CSRF", csrf);
  }
  const response = await fetch(BASE + path, { ...init, method, headers, credentials: "same-origin", cache: "no-store" });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const error = body as { code?: ErrorCode; message?: string; request_id?: string } | null;
    throw new ApiError({ status: response.status, code: error?.code ?? "UNAVAILABLE", message: error?.message ?? `HTTP ${response.status}`, requestId: error?.request_id });
  }
  return body as T;
}

export interface GPUTierAvailability { registered_types?: number; capacity_known?: boolean; total?: number | null; available?: number | null }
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

export const environmentsApi = {
  listGPUTypes: () => request<{ items: GPUType[]; tiers?: Record<string, GPUTierAvailability> }>("/gpu-types"),
  listEnvironments: () => request<{ items: Environment[] }>("/environments"),
  getEnvironment: (id: string) => request<Environment>(`/environments/${encodeURIComponent(id)}`),
  listMyImageRequests: () => request<{ items: ImageRequest[] }>("/image-requests"),
  createImageRequest: (body: ImageRequestCreate, key: string) =>
    request<ImageRequest>("/image-requests", { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": key } }),
  cancelImageRequest: (id: string, reason: string, key: string) =>
    request<ImageRequest>(`/image-requests/${encodeURIComponent(id)}/cancel`, { method: "POST", body: JSON.stringify({ reason }), headers: { "Idempotency-Key": key } }),
  adminListImageRequests: () => request<{ items: ImageRequest[] }>("/admin/image-requests"),
  adminListEnvironments: () => request<{ items: Environment[] }>("/admin/environments"),
  adminCreateEnvironment: (body: { environment_id: string; name: string; series: string; description?: string }, key: string) =>
    request<Environment>("/admin/environments", { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": key } }),
  adminCreateVersion: (environmentId: string, body: Record<string, unknown>, key: string) =>
    request<EnvironmentVersion>(`/admin/environments/${encodeURIComponent(environmentId)}/versions`, { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": key } }),
  adminPublish: (environmentId: string, versionId: string, reason: string, key: string) =>
    request<EnvironmentVersion>(`/admin/environments/${encodeURIComponent(environmentId)}/versions/${encodeURIComponent(versionId)}/publish`, { method: "POST", body: JSON.stringify({ reason }), headers: { "Idempotency-Key": key } }),
  adminStatus: (environmentId: string, versionId: string, status: "deprecated" | "revoked", reason: string, key: string) =>
    request<EnvironmentVersion>(`/admin/environments/${encodeURIComponent(environmentId)}/versions/${encodeURIComponent(versionId)}/status`, { method: "POST", body: JSON.stringify({ status, reason }), headers: { "Idempotency-Key": key } }),
  adminReview: (id: string, decision: "approve" | "reject", reason: string, key: string) =>
    request<ImageRequest>(`/admin/image-requests/${encodeURIComponent(id)}/review`, { method: "POST", body: JSON.stringify({ decision, reason }), headers: { "Idempotency-Key": key } }),
  adminProgress: (id: string, state: "building" | "testing" | "available" | "failed", reason: string, versionId: string | null, key: string) =>
    request<ImageRequest>(`/admin/image-requests/${encodeURIComponent(id)}/progress`, { method: "POST", body: JSON.stringify({ state, reason, delivered_environment_version_id: versionId ?? undefined }), headers: { "Idempotency-Key": key } }),
};

// Production uses PortalApis unified CSRF/401 lifecycle. The legacy module is
