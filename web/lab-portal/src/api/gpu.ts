import type { AccessRequest, Grant, ResourceSpec } from "./types";
import type { GPUType } from "./environments";
import { formatBytes } from "../lib/format";

export interface GPURequestSelection { type_id: string; count: number }
export type CreateRequestWithGPU = import("./types").CreateRequest & { gpu?: GPURequestSelection };
export interface RequestSpecWithGPU extends ResourceSpec { gpu_type_id?: string }
export interface GrantMaxSpecWithGPU extends ResourceSpec { gpu_type_id?: string }

export function requestGPUType(request: AccessRequest): string | null {
  return (request.spec as RequestSpecWithGPU).gpu_type_id ?? null;
}
export function grantGPUType(grant: Grant): string | null {
  return (grant.spec.max_spec as GrantMaxSpecWithGPU).gpu_type_id ?? null;
}

/** 只使用目录真实字段；可见显存优先，绝不把标称 16GiB 当可见 15GiB。 */
export function gpuTypeDisplay(typeId: string | null | undefined, count: number, type?: GPUType | null): string {
  if (!typeId) return "型号未记录/无法确认";
  if (!type) return `${typeId} × ${count} 张整卡（目录无此型号，显存无法确认）`;
  const parts = [`${type.product_name}（${typeId}）`, `${count} 张整卡`];
  if (type.visible_memory_bytes && type.visible_memory_bytes > 0) parts.push(`可见显存 ${formatBytes(type.visible_memory_bytes)}`);
  else if (type.nominal_memory_bytes && type.nominal_memory_bytes > 0) parts.push(`标称显存 ${formatBytes(type.nominal_memory_bytes)}`);
  else if (type.memory_bytes > 0) parts.push(`显存 ${formatBytes(type.memory_bytes)}`);
  else parts.push("显存未提供");
  if (type.mixed_card_node) parts.push("混卡节点，无法确认精确分配");
  return parts.join(" · ");
}

export function gpuRequestLabel(typeId: string | null, count: number, type?: GPUType | null): string {
  return gpuTypeDisplay(typeId, count, type);
}

export type GPUTier = 'standard' | 'premium';
export type CreateRequestWithTier = CreateRequestWithGPU & { gpu_tier?: GPUTier; gpu_scope?: 'tier' | 'tier_extra' | 'training' | 'type' };
export interface GPUTierAvailability { registered_types?: number; capacity_known?: boolean; total?: number | null; available?: number | null }
export function requestTier(request: AccessRequest): GPUTier | null {
  const value = (request as AccessRequest & { gpu_tier?: string }).gpu_tier;
  return value === 'standard' || value === 'premium' ? value : null;
}

export function requestGpuCount(request: AccessRequest): number {
  return (request.spec.gpu_standard ?? 0) + (request.spec.gpu_premium ?? 0) || 1;
}
export function activeGrantCount(me: import('./types').Me | null, pool: string): number {
  if (!me) return 0;
  const now = Date.now();
  const grant = me.grants.find((item) => item.spec.gpu_scope !== 'training' && item.spec.pool === pool && item.state === 'ACTIVE' && new Date(item.valid_from).getTime() <= now && new Date(item.valid_until).getTime() > now);
  if (!grant) return 0;
  return Math.max(1, (grant.spec.max_spec.gpu_standard ?? 0) + (grant.spec.max_spec.gpu_premium ?? 0));
}

export interface GPUAuthorizationItem {
  grant_id: string; pool: string; gpu_tier?: string;
  allowed_cards: number; used_cards: number; remaining_cards: number;
  state: string; valid_from: string; valid_until: string;
  gpu_scope?: string;
}
export interface GPUPoolAuthorization {
  pool: string; direct_eligible: boolean; account_limit_cards: number;
  account_used_cards: number; account_reserved_cards: number;
  remaining_cards: number; request_max_cards: number;
  base_cards?: number;
  extra_cards?: number;
  effective_limit_cards?: number;
  extra_valid_until?: string | null;
}
export interface GPUAuthorizationView {
  items: GPUAuthorizationItem[];
  account_limit_cards: number;
  account_used_cards: number;
  account_remaining_cards: number;
  pools?: Record<string, GPUPoolAuthorization>;
}
