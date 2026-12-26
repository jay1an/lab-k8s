import type { Me, PoolId } from "../api/types";

export function workspaceBaseCards(me: Me, pool: PoolId): number {
  if (pool === "gpu-standard") return me.usage.limits.gpu_standard ?? 0;
  if (pool === "gpu-premium") return me.usage.limits.gpu_premium ?? 0;
  return 0;
}

export function poolAccess(me: Me | null, poolId: PoolId): { allowed: boolean; kind: "direct" | "grant" | "planned" | "expired" | "none" } {
  if (!me || me.subject.status !== "active") return { allowed: false, kind: "none" };
  const pool = me.pools.find((item) => item.id === poolId);
  if (!pool?.open) return { allowed: false, kind: "none" };
  if (workspaceBaseCards(me, poolId) > 0) return { allowed: true, kind: "direct" };
  const now = Date.now();
  const grants = me.grants.filter((grant) => grant.spec.gpu_scope !== 'training' && grant.spec.pool === poolId);
  const active = grants.find((grant) => grant.state === "ACTIVE" && new Date(grant.valid_from).getTime() <= now && new Date(grant.valid_until).getTime() > now);
  if (active) return { allowed: true, kind: "grant" };

  if (pool && !pool.requires_approval_for.includes(me.subject.tier)) return { allowed: true, kind: "direct" };
  const planned = grants.find((grant) => grant.state === "SCHEDULED" || new Date(grant.valid_from).getTime() > now);
  if (planned) return { allowed: false, kind: "planned" };
  const expired = grants.find((grant) => grant.state === "EXPIRED" || new Date(grant.valid_until).getTime() <= now);
  if (expired) return { allowed: false, kind: "expired" };
  return { allowed: false, kind: "none" };
}

/** Keep the welcome page and its navigation in sync. Existing disks under
 * maintenance must keep their usual shortcuts, grants and history. */
export function awaitingFirstHome(me: Me | null): boolean {
  return !!me && me.subject.status === "active" && me.subject.tier === "basic" && !me.subject.is_admin
    && me.home.quota.hard_limit_bytes == null
    && ["NOT_CONFIGURED", "PROVISIONING", "FAILED"].includes(me.home.status)
}

type CPUAccess = { open: boolean; requires_approval_for: string[] } | undefined;
type CPUIssue = { message: string; action?: "apply" | "storage" };

/** 入口按原因提供下一步操作，避免依赖中文提示的具体措辞。 */
export function cpuCreationIssue(me: Me | null, pool: CPUAccess): CPUIssue | null {
  if (!me) return { message: "账号信息尚未加载，请刷新后重试。" };
  if (me.subject.status !== "active") return { message: "账号已停用，请联系管理员恢复。" };
  if (!pool) return { message: "暂时无法读取 CPU 资源，请刷新后重试。" };
  if (!pool.open) return { message: "CPU 资源池当前未开放。" };
  if (pool.requires_approval_for.includes(me.subject.tier)) return { action: "apply", message: "创建 CPU 工作区仍需审批。" };
  if (me.home.status === "PROVISIONING") return { action: "storage", message: "个人盘正在配置，完成后即可创建工作区。" };
  if (me.home.status === "FAILED") return { action: "storage", message: "个人盘配置失败，请联系管理员。" };
  if (me.home.status !== "READY" || !me.home.quota.configured) return { action: "storage", message: "个人盘尚未就绪，请检查容量和状态。" };
  return null;
}

export function cpuCreationBlocker(me: Me | null, pool: CPUAccess): string | null {
  return cpuCreationIssue(me, pool)?.message ?? null;
}
