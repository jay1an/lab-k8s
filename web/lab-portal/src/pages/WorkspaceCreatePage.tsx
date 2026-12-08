import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Field, PageHeader, Section, Skeleton } from "../components/ui";
import { usePortal } from "../portal/PortalProvider";
import { useAsync } from "../hooks/useAsync";
import { r15Client } from "../api/r15-adapter";
import { formatBytes, formatDateTime } from "../lib/format";
import type { GPUType } from "../api/environments";
import { poolAccess } from "../lib/pool_access";
import { activeGrantCount } from "../api/gpu";

export function WorkspaceCreatePage() {
  const { api, me } = usePortal();
  const [params] = useSearchParams();
  const pool = params.get("pool") === "gpu-premium" ? "gpu-premium" : "gpu-standard";
  const client = r15Client(api);
  const types = useAsync(() => client.listGPUTypes(), [api]);
  const envs = useAsync(() => client.listEnvironments(), [api]);
  const authz = useAsync(() => (api.getGpuAuthorizations ? api.getGpuAuthorizations() : Promise.resolve(null)), [api]);
  const [typeId, setTypeId] = useState("");
  const [environmentId, setEnvironmentId] = useState("");
  const [gpuCount, setGpuCount] = useState(1);
  const tier = pool === "gpu-premium" ? "premium" : "standard";
  const models = (types.data?.items ?? []).filter((type) => type.tier === tier);
  const selected = models.find((type) => type.type_id === typeId) ?? null
  const access = poolAccess(me, pool);
  const blocked = (type: GPUType) => !type.schedulable || !type.capacity_known || !type.whole_card || type.mixed_card_node || type.available === null || type.available <= 0;
  const published = (envs.data?.items ?? []).flatMap((env) => env.versions.filter((v) => v.status === "published").map((v) => ({ env, version: v }))).flatMap(({ env, version }) => {
    const options = version.creation_options?.length ? version.creation_options : version.gpu_type_ids?.length && version.coder_environment_value ? [{ pool, template_slug: version.template_slug ?? (pool === 'gpu-premium' ? 'lab-gpu-premium' : 'lab-gpu-t4'), gpu_type_ids: version.gpu_type_ids, coder_environment_value: version.coder_environment_value }] : [];
    const option = options.find((candidate) => candidate.pool === pool && candidate.gpu_type_ids.includes(typeId));
    return option ? [{ env, version, option }] : [];
  });
  const selectedEnv = published.find(({ version }) => version.version_id === environmentId) ?? null;
  const capacity = selected?.available ?? null;
  const granted = activeGrantCount(me, pool);
  const now = Date.now();
  const authItem = authz.data?.items.find((item) => item.pool === pool && item.state === 'ACTIVE' && new Date(item.valid_from).getTime() <= now && new Date(item.valid_until).getTime() > now);
  const poolView = authz.data?.pools?.[pool];
  const accountRemaining = authz.data ? authz.data.account_remaining_cards : granted;
  const effectiveLimit = poolView?.effective_limit_cards ?? poolView?.account_limit_cards ?? 0;
  const accountAvailable = poolView ? Math.max(0, effectiveLimit - poolView.account_used_cards - poolView.account_reserved_cards) : Math.max(0, accountRemaining);
  const remainingCards = poolView
    ? Math.max(0, poolView.remaining_cards)
    : authItem
      ? Math.max(0, Math.min(authItem.remaining_cards, accountRemaining))
      : access.kind === 'grant'
        ? Math.max(0, granted)
        : access.kind === 'direct'
          ? Math.max(0, accountRemaining)
          : 0;
  // 单节点容量缺失/null 只允许单卡，不能用跨节点总量解锁多卡；显式 0 禁用。
  const nodeMax = !selected ? 0 : selected.max_single_node == null ? 1 : selected.max_single_node;
  const legacySingleCard = selectedEnv?.option.pool === "gpu-standard" && selectedEnv.option.template_slug === "lab-gpu-t4";
  const templateMax = selectedEnv?.option.max_gpu_cards ?? (legacySingleCard ? 1 : 0);
  const maxCards = Math.max(0, Math.min(capacity ?? 0, nodeMax, remainingCards, accountAvailable, templateMax));
  const effectiveCount = Math.min(Math.max(1, gpuCount), Math.max(1, maxCards));
  const baseAllowed = (poolView?.base_cards ?? 0) > 0;
  const allowed = access.allowed || baseAllowed;
  const canCreate = Boolean(allowed && selected && selectedEnv && maxCards > 0 && capacity !== null && capacity >= effectiveCount);
  const templateUrl = selectedEnv ? `/templates/${selectedEnv.option.template_slug}/workspace?param.gpu_type_id=${encodeURIComponent(typeId)}&param.gpu_count=${effectiveCount}&param.environment=${encodeURIComponent(selectedEnv.option.coder_environment_value)}` : "";
  return (
    <>
      <PageHeader title={`创建${pool === "gpu-premium" ? "高级" : "标准"} GPU 工作区`} description="在获授权等级内选择型号、整卡数量和兼容环境；数量受授权余量、型号单节点容量与模板配置共同限制。" actions={<Link className="btn btn-ghost" to="/">返回总览</Link>} />
      {!allowed ? (
        <Alert tone="warning" title={access.kind === "planned" ? "授权尚未生效" : access.kind === "expired" ? "授权已到期" : "尚未获得该等级授权"}>
          {access.kind === "planned" ? "当前授权还未生效，请等待生效时间。" : access.kind === "expired" ? "授权已到期，请重新申请。" : "请先在资源池申请并等待管理员审批；未获授权的创建会被 Policy 拒绝。"}
        </Alert>
      ) : null}
      <Section title="GPU 型号" description="可用量来自最近一次快照；已满或采样未知的型号不可选。">
        {types.loading ? <Skeleton lines={3} /> : null}
        {types.error ? <Alert tone="warning" title="型号目录不可用">无法确认可用型号与容量，暂不能创建。</Alert> : null}
        <div className="form-grid">
          <Field label="型号" required>
            <select value={typeId} onChange={(e) => { setTypeId(e.target.value); setEnvironmentId(""); }}>
              <option value="">选择型号</option>
              {models.map((type) => <option key={type.type_id} value={type.type_id} disabled={blocked(type)}>{type.product_name}{type.available != null ? ` · 可用 ${type.available}` : " · 容量未知"}</option>)}
            </select>
          </Field>
          <Field label="环境版本" required>
            <select value={environmentId} onChange={(e) => setEnvironmentId(e.target.value)} disabled={!selected}>
              <option value="">{selected ? "选择已批准且兼容的环境" : "先选择型号"}</option>
              {published.map(({ env, version }) => <option key={version.version_id} value={version.version_id}>{env.name} / {version.version_label}</option>)}
            </select>
          </Field>
          <Field label="整卡数量" hint={`该池剩余 ${remainingCards} 张；型号跨节点可用 ${capacity ?? "未知"} 张，单节点最多 ${selected?.max_single_node ?? "未知"} 张，模板最多 ${selectedEnv?.option.max_gpu_cards ?? "未知"} 张。`} required>
            <select value={effectiveCount} onChange={(e) => setGpuCount(Number(e.target.value))} disabled={!selected || maxCards === 0}>
              {Array.from({ length: maxCards }, (_, i) => i + 1).map((count) => <option key={count} value={count}>{count} 张</option>)}
            </select>
          </Field>
        </div>
        {selected ? <p className="muted small">{selected.product_name} · 显存 {selected.visible_memory_bytes ? formatBytes(selected.visible_memory_bytes) : selected.nominal_memory_bytes ? formatBytes(selected.nominal_memory_bytes) : "未提供"} · 整卡 1 张 · {selected.available} 张可用</p> : null}
        {authz.data && remainingCards === 0 ? <Alert tone="warning" title="没有剩余卡额度">当前授权有效期内的卡已占满；停止工作区释放后刷新页面，或等待授权到期/重新申请。</Alert> : null}
        {selected && published.length === 0 ? <Alert tone="warning" title="没有兼容环境">该型号没有服务端登记的可创建环境版本；不会用名称猜测兼容性。</Alert> : null}
        {selectedEnv ? <p className="muted small">环境：{selectedEnv.env.name} / {selectedEnv.version.version_label} · Coder 参数 {selectedEnv.option.coder_environment_value}</p> : null}
      </Section>
      <Section title="账号额度" description="CPU/内存使用账号现有额度；不会因 GPU 授权提高长期额度。">
        <p className="muted small">账号 CPU 可用 {me?.usage.effective.cpu_millicores != null ? `${(me.usage.effective.cpu_millicores / 1000).toFixed(2)} vCPU` : "未知"} · 内存可用 {me?.usage.effective.memory_bytes != null ? formatBytes(me.usage.effective.memory_bytes) : "未知"}</p>
        <p className="muted small">账号 GPU：基础 {poolView?.base_cards ?? poolView?.account_limit_cards ?? "未知"} 张 + 额外 {poolView?.extra_cards ?? 0} 张 = 有效上限 {poolView?.effective_limit_cards ?? poolView?.account_limit_cards ?? "未知"} 张 · 已占 {poolView ? poolView.account_used_cards + poolView.account_reserved_cards : "未知"} 张 · 可用 {poolView ? accountAvailable : "未知"} 张</p>
        <p className="muted small">本等级授权：上限 {authItem?.allowed_cards ?? granted} 张 · 已占 {authItem?.used_cards ?? 0} 张 · 剩余 {remainingCards} 张{poolView?.extra_valid_until ?? authItem?.valid_until ? ` · 额外额度到期 ${formatDateTime(poolView?.extra_valid_until ?? authItem?.valid_until ?? "")}` : ""}</p>
        <p className="quota-footnote">创建由官方 Coder 模板执行，CPU/内存规格在 Coder 表单按账号额度选择；门户不写入固定规格。</p>
      </Section>
      {canCreate ? <a className="btn btn-primary" href={templateUrl}>在 Coder 中创建</a> : <button className="btn btn-primary" disabled>在 Coder 中创建</button>}
    </>
  );
}
