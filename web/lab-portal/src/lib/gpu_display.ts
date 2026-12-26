import type { AccessRequest, Grant } from "../api/types";

export interface TierView { tier: "standard" | "premium"; count: number; extra?: boolean; training?: boolean }
type MaybeScope = { gpu_scope?: string | null };
type GPUCounts = { gpu_standard?: number | null; gpu_premium?: number | null; gpu_type_id?: string | null };

/** 等级申请/授权的唯一判定：服务端 gpu_scope=tier，或旧接口上 GPU 池且无型号的等级形状。 */
export function requestTierView(request: AccessRequest): TierView | null {
  if (request.pool !== "gpu-standard" && request.pool !== "gpu-premium") return null;
  const scope = (request as AccessRequest & MaybeScope).gpu_scope;
  const spec = request.spec as typeof request.spec & GPUCounts;
  const count = (spec.gpu_standard ?? 0) + (spec.gpu_premium ?? 0);
  if (scope !== "tier" && scope !== "tier_extra" && scope !== "training" && (scope != null || spec.gpu_type_id || count <= 0)) return null;
  return { tier: request.pool === "gpu-premium" ? "premium" : "standard", count: Math.max(1, count), extra: scope === "tier_extra", training: scope === "training" };
}

export function grantTierView(grant: Grant): TierView | null {
  if (grant.spec.pool !== "gpu-standard" && grant.spec.pool !== "gpu-premium") return null;
  const scope = (grant.spec as typeof grant.spec & MaybeScope).gpu_scope;
  const spec = grant.spec.max_spec as typeof grant.spec.max_spec & GPUCounts;
  const count = (spec.gpu_standard ?? 0) + (spec.gpu_premium ?? 0);
  if (scope !== "tier" && scope !== "tier_extra" && scope !== "training" && (scope != null || spec.gpu_type_id || count <= 0)) return null;
  return { tier: grant.spec.pool === "gpu-premium" ? "premium" : "standard", count: Math.max(1, count), extra: scope === "tier_extra", training: scope === "training" };
}

export function tierLabel(view: TierView): string {
  if (view.training) return "单次训练 · " + view.count + " 张" + (view.tier === 'premium' ? '高级' : '标准') + " GPU";
  return `${view.tier === "premium" ? "高级" : "标准"} GPU · ${view.extra ? "额外 " : ""}${view.count} 张`;
}
export function tierPoolLabel(pool: string): string {
  return pool === "gpu-premium" ? "高级" : "标准";
}
