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
export interface GPUType {
  type_id: string;
  vendor: string;
  product_name: string;
  memory_bytes: number;
  nominal_memory_bytes?: number;
  visible_memory_bytes?: number;
  tier?: string;
  whole_card: boolean;
  schedulable?: boolean;
  mixed_card_node?: boolean;
  capacity_known: boolean;
  total: number | null;
  available: number | null;
  max_single_node?: number | null;
  node_selector?: Record<string, string>;
}
export type EnvironmentVersionStatus = "draft" | "testing" | "published" | "deprecated" | "revoked";
export interface CreationOption { pool: string; template_slug: string; gpu_type_ids: string[]; coder_environment_value: string; max_gpu_cards?: number | null }
export type WorkspaceImagePool = "cpu" | "gpu-standard" | "gpu-premium";
export interface WorkspaceImage {
  template_slug: string;
  template_version_id: string;
  environment: string;
  label: string;
  pool: WorkspaceImagePool;
  default: boolean;
  jupyter: boolean;
  gpu_type_ids: string[];
  max_gpu_cards: number;
  kind?: "official" | "personal";
  personal_image_id?: string;
  pin_version?: boolean;
  visibility?: "private" | "public";
}
export interface EnvironmentVersion {
  coder_template_id?: string | null;
  build_evidence?: string;
  verification_evidence?: string;
  status_reason?: string;
  coder_template_version_id?: string;
  version_id: string;
  environment_id: string;
  version_label: string;
  status: EnvironmentVersionStatus;
  image_ref?: string;
  python_version?: string;
  cuda_version?: string;
  pytorch_version?: string;
  ide_version?: string;
  agent_versions?: Record<string, string>;
  published_at?: string | null;
  created_at?: string;
  creation_options?: CreationOption[];
  gpu_type_ids?: string[];
  coder_environment_value?: string;
  template_slug?: string;
}
export interface Environment { environment_id: string; name: string; series: string; description?: string; versions: EnvironmentVersion[] }
export type ImageRequestStatus = "pending" | "reviewing" | "approved" | "rejected" | "building" | "testing" | "available" | "failed" | "cancelled";
export interface ImageRequest {
  request_id: string;
  requester_id?: string;
  status: ImageRequestStatus;
  purpose: string;
  base_environment: string;
  packages: Array<{ name: string; version?: string }>;
  gpu_required?: boolean;
  nvcc_required?: boolean;
  reference_urls?: string[];
  admin_reason?: string;
  delivered_environment_version_id?: string | null;
  created_at?: string;
  updated_at?: string;
}
export interface ImageRequestCreate {
  purpose: string;
  base_environment: string;
  packages?: Array<{ name: string; version?: string }>;
  gpu_required?: boolean;
  nvcc_required?: boolean;
  reference_urls?: string[];
  related_environment_id?: string;
}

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
