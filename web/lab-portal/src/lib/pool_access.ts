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
