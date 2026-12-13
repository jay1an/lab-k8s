import type { Me, PoolId } from "../api/types";

export function poolAccess(me: Me | null, poolId: PoolId): { allowed: boolean; kind: "direct" | "grant" | "planned" | "expired" | "none" } {
  if (!me) return { allowed: false, kind: "none" };
  const now = Date.now();
  const grants = me.grants.filter((grant) => grant.spec.pool === poolId);
  const active = grants.find((grant) => grant.state === "ACTIVE" && new Date(grant.valid_from).getTime() <= now && new Date(grant.valid_until).getTime() > now);
  if (active) return { allowed: true, kind: "grant" };
  const pool = me.pools.find((item) => item.id === poolId);
  if (pool && !pool.requires_approval_for.includes(me.subject.tier)) return { allowed: true, kind: "direct" };
  const planned = grants.find((grant) => grant.state === "SCHEDULED" || new Date(grant.valid_from).getTime() > now);
  if (planned) return { allowed: false, kind: "planned" };
  const expired = grants.find((grant) => grant.state === "EXPIRED" || new Date(grant.valid_until).getTime() <= now);
  if (expired) return { allowed: false, kind: "expired" };
  return { allowed: false, kind: "none" };
}

/** CPU 创建工作区统一入口条件；返回 null 表示允许进入官方模板，否则给成员具体原因。 */
export function cpuCreationBlocker(me: Me | null, pool: { open: boolean; requires_approval_for: string[] } | undefined): string | null {
  if (!me) return "账号信息尚未加载，请刷新页面后重试。";
  if (me.subject.status !== "active") return "账号已停用，无法创建工作区；请联系管理员恢复账号。";
  if (!pool) return "CPU 资源池信息不可用；请稍后刷新或联系管理员。";
  if (!pool.open) return "CPU 资源池当前未开放；请联系管理员。";
  if (pool.requires_approval_for.includes(me.subject.tier)) return "你的等级创建 CPU 工作区仍需审批；请先提交申请或联系管理员。";
  if (me.home.status === "PROVISIONING") return "个人盘正在配置，完成后即可创建工作区；请稍后在个人磁盘查看状态。";
  if (me.home.status === "FAILED") return "个人盘配置失败，创建工作区会被阻止；请联系管理员处理后再试。";
  if (me.home.status !== "READY" || !me.home.quota.configured) return "个人盘尚未就绪或容量未配置；请先到个人磁盘查看状态，或联系管理员。";
  return null;
}
