import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../api";
import { activeGrantCount } from "../api/gpu";
import type { GPUAuthorizationView } from "../api/gpu";
import type { Environment, GPUTierAvailability, GPUType, WorkspaceImage } from "../api/environments";
import { r15Client } from "../api/r15-adapter";
import { Alert, ErrorState, Field, PageHeader, Section, Skeleton } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { formatBytes, formatDateTime } from "../lib/format";
import { cpuCreationBlocker, poolAccess } from "../lib/pool_access";
import {
  buildWorkspaceUrl,
  dedupeWorkspaceImages,
  legacyChoices,
  poolFromQuery,
  workspaceImageChoices,
  type WorkspaceChoice,
  type WorkspacePool,
} from "../lib/workspace_catalog";
import { usePortal } from "../portal/PortalProvider";

type ImagesState = { mode: "new"; items: WorkspaceImage[] } | { mode: "legacy" };
type GPUTypeList = { items: GPUType[]; tiers?: Record<string, GPUTierAvailability> };
type EnvironmentList = { items: Environment[] };

function isMissingEndpoint(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 405 || error.status === 501);
}

export function WorkspaceCreatePage() {
  const { api, me } = usePortal();
  const [params, setParams] = useSearchParams();
  const pool = poolFromQuery(params.get("pool"));
  const client = r15Client(api);
  const [typeId, setTypeId] = useState("");
  const [environmentValue, setEnvironmentValue] = useState("");
  const [gpuCount, setGpuCount] = useState(1);
  const previousPool = useRef(pool);

  const workspaceImages = useAsync<ImagesState>(async () => {
    let response: { items: WorkspaceImage[] } | null;
    try {
      response = await client.listWorkspaceImages();
    } catch (error) {
      if (isMissingEndpoint(error)) return { mode: "legacy" };
      throw error;
    }
    if (!response) return { mode: "legacy" };
    return { mode: "new", items: dedupeWorkspaceImages(Array.isArray(response.items) ? response.items : []) };
  }, [api]);
  const mode = workspaceImages.data?.mode;

  const types = useAsync<GPUTypeList>(() => {
    if (pool === "cpu" || workspaceImages.error || mode === undefined) return Promise.resolve({ items: [], tiers: {} });
    return client.listGPUTypes();
  }, [api, pool, mode, workspaceImages.error]);

  const envs = useAsync<EnvironmentList>(() => {
    if (mode !== "legacy" || pool === "cpu" || workspaceImages.error) return Promise.resolve({ items: [] });
    return client.listEnvironments();
  }, [api, mode, pool, workspaceImages.error]);

  const authz = useAsync<GPUAuthorizationView | null>(() => {
    if (pool === "cpu" || workspaceImages.error) return Promise.resolve(null);
    return api.getGpuAuthorizations ? api.getGpuAuthorizations() : Promise.resolve(null);
  }, [api, pool, workspaceImages.error]);

  const choices = useMemo<WorkspaceChoice[]>(() => {
    if (pool === "cpu") {
      return mode === "new" && workspaceImages.data?.mode === "new"
        ? workspaceImageChoices(workspaceImages.data.items, "cpu", "")
        : [];
    }
    if (mode === "new" && workspaceImages.data?.mode === "new") {
      return workspaceImageChoices(workspaceImages.data.items, pool, typeId);
    }
    return mode === "legacy" ? legacyChoices(envs.data?.items ?? [], pool, typeId) : [];
  }, [pool, mode, workspaceImages.data, envs.data, typeId]);

  const tier = pool === "gpu-premium" ? "premium" : "standard";
  const models = (types.data?.items ?? []).filter((type) => type.tier === tier);
  const selected = models.find((type) => type.type_id === typeId) ?? null;
  const blocked = (type: GPUType) => !type.schedulable || !type.capacity_known || !type.whole_card || type.mixed_card_node || type.available === null || type.available <= 0;
  const selectableModels = models.filter((type) => !blocked(type));
  const autoModelId = selectableModels.length === 1 ? selectableModels[0].type_id : "";
  const modelSignature = models.map((type) => `${type.type_id}:${blocked(type) ? 1 : 0}`).join("|");

  const access = poolAccess(me, pool);
  const capacity = selected?.available ?? null;
  const granted = activeGrantCount(me, pool);
  const now = Date.now();
  const authItem = authz.data?.items.find((item) => item.pool === pool && item.state === "ACTIVE" && new Date(item.valid_from).getTime() <= now && new Date(item.valid_until).getTime() > now);
  const poolView = authz.data?.pools?.[pool];
  const accountRemaining = authz.data ? authz.data.account_remaining_cards : granted;
  const effectiveLimit = poolView?.effective_limit_cards ?? poolView?.account_limit_cards ?? 0;
  const accountAvailable = poolView ? Math.max(0, effectiveLimit - poolView.account_used_cards - poolView.account_reserved_cards) : Math.max(0, accountRemaining);
  const remainingCards = poolView
    ? Math.max(0, poolView.remaining_cards)
    : authItem
      ? Math.max(0, Math.min(authItem.remaining_cards, accountRemaining))
      : access.kind === "grant"
        ? Math.max(0, granted)
        : access.kind === "direct"
          ? Math.max(0, accountRemaining)
          : 0;
  const nodeMax = !selected ? 0 : selected.max_single_node == null ? 1 : selected.max_single_node;
  const templateMax = pool === "cpu" ? 0 : choices.reduce((max, choice) => Math.max(max, choice.maxGpuCards), 0);
  const maxCards = Math.max(0, Math.min(capacity ?? 0, nodeMax, remainingCards, accountAvailable, templateMax));
  const effectiveCount = Math.min(Math.max(1, gpuCount), Math.max(1, maxCards));
  const baseAllowed = (poolView?.base_cards ?? 0) > 0;
  const allowed = access.allowed || baseAllowed;

  const selectableChoices = useMemo(
    () => (pool === "cpu" ? choices : choices.filter((choice) => choice.maxGpuCards >= effectiveCount)),
    [choices, pool, effectiveCount],
  );
  const selectedChoice = selectableChoices.find((choice) => choice.value === environmentValue) ?? null;
  const defaultChoices = selectableChoices.filter((choice) => choice.default);
  const autoChoice = selectableChoices.length === 1
    ? selectableChoices[0]
    : defaultChoices.length === 1
      ? defaultChoices[0]
      : null;
  const autoValue = autoChoice?.value ?? "";
  const choiceSignature = selectableChoices
    .map((choice) => `${choice.value}:${choice.templateSlug}:${choice.environment}:${choice.maxGpuCards}:${choice.default ? 1 : 0}:${choice.label}`)
    .join("|");

  const cpuPool = me?.pools.find((item) => item.id === "cpu");
  const cpuBlocker = pool === "cpu" ? cpuCreationBlocker(me, cpuPool) : null;

  useEffect(() => {
    if (previousPool.current === pool) return;
    previousPool.current = pool;
    setTypeId("");
    setEnvironmentValue("");
    setGpuCount(1);
  }, [pool]);

  useEffect(() => {
    setTypeId((current) => {
      if (current && models.some((type) => type.type_id === current && !blocked(type))) return current;
      return autoModelId;
    });
  }, [pool, modelSignature, autoModelId]);

  useEffect(() => {
    setEnvironmentValue((current) => {
      if (current && selectableChoices.some((choice) => choice.value === current)) return current;
      return autoValue;
    });
  }, [pool, typeId, effectiveCount, choiceSignature, autoValue]);

  const choosePool = (next: WorkspacePool) => {
    if (next === pool) return;
    const nextParams = new URLSearchParams(params);
    nextParams.set("pool", next);
    setParams(nextParams, { replace: true });
    setTypeId("");
    setEnvironmentValue("");
    setGpuCount(1);
  };

  const chooseGpu = () => {
    if (pool === "cpu") choosePool("gpu-standard");
  };

  const chooseModel = (value: string) => {
    const model = models.find((type) => type.type_id === value);
    if (value && (!model || blocked(model))) {
      setTypeId("");
      setEnvironmentValue("");
      setGpuCount(1);
      return;
    }
    setTypeId(value);
    setEnvironmentValue("");
    setGpuCount(1);
  };

  const chooseEnvironment = (value: string) => {
    if (!value) {
      setEnvironmentValue("");
      return;
    }
    const choice = choices.find((item) => item.value === value);
    if (!choice || (pool !== "cpu" && choice.maxGpuCards < effectiveCount)) {
      setEnvironmentValue("");
      return;
    }
    setEnvironmentValue(value);
  };

  const canCreate = pool === "cpu"
    ? mode === "new" && !cpuBlocker && selectedChoice !== null
    : allowed && selected !== null && selectedChoice !== null && maxCards > 0 && capacity !== null && capacity >= effectiveCount;
  const templateUrl = selectedChoice ? buildWorkspaceUrl(selectedChoice, typeId, effectiveCount) : "";
  const title = pool === "cpu" ? "创建 CPU 工作区" : `创建${pool === "gpu-premium" ? "高级" : "标准"} GPU 工作区`;

  const header = (
    <>
      <PageHeader title={title} actions={<Link className="btn btn-ghost" to="/">返回总览</Link>} />
      <div className="chip-row" role="group" aria-label="工作区类型">
        <button type="button" className={`chip${pool === "cpu" ? " chip-active" : ""}`} aria-pressed={pool === "cpu"} onClick={() => choosePool("cpu")}>CPU</button>
        <button type="button" className={`chip${pool !== "cpu" ? " chip-active" : ""}`} aria-pressed={pool !== "cpu"} onClick={chooseGpu}>GPU</button>
      </div>
      {pool !== "cpu" ? (
        <div className="chip-row" role="group" aria-label="GPU 池">
          <button type="button" className={`chip${pool === "gpu-standard" ? " chip-active" : ""}`} aria-pressed={pool === "gpu-standard"} onClick={() => choosePool("gpu-standard")}>标准</button>
          <button type="button" className={`chip${pool === "gpu-premium" ? " chip-active" : ""}`} aria-pressed={pool === "gpu-premium"} onClick={() => choosePool("gpu-premium")}>高级</button>
        </div>
      ) : null}
    </>
  );

  if (workspaceImages.error) {
    return (
      <>
        {header}
        <ErrorState error={workspaceImages.error} onRetry={workspaceImages.reload} />
      </>
    );
  }

  if (workspaceImages.loading || mode === undefined) {
    return (
      <>
        {header}
        <Skeleton lines={4} />
      </>
    );
  }

  const gpuError = pool === "cpu" ? null : types.error ?? (mode === "legacy" ? envs.error : null) ?? authz.error;
  if (gpuError) {
    const retry = types.error ? types.reload : mode === "legacy" && envs.error ? envs.reload : authz.reload;
    return (
      <>
        {header}
        <ErrorState error={gpuError} onRetry={retry} />
      </>
    );
  }

  if (pool !== "cpu" && (types.loading || (mode === "legacy" && envs.loading) || authz.loading)) {
    return (
      <>
        {header}
        <Skeleton lines={5} />
      </>
    );
  }

  if (mode === "legacy" && pool === "cpu") {
    return (
      <>
        {header}
        {cpuBlocker ? <Alert tone="warning" title="暂时无法创建 CPU 工作区">{cpuBlocker}</Alert> : null}
        {cpuBlocker ? <button className="btn btn-primary" disabled>在 Coder 中创建</button> : <a className="btn btn-primary" href="/templates">在 Coder 中创建</a>}
      </>
    );
  }

  if (pool === "cpu") {
    return (
      <>
        {header}
        {cpuBlocker ? <Alert tone="warning" title="暂时无法创建 CPU 工作区">{cpuBlocker}</Alert> : null}
        <Section title="环境">
          {choices.length === 0 ? <Alert tone="warning" title="没有可用基础环境">当前没有已审核的可用基础环境。</Alert> : null}
          <div className="form-grid">
            <Field label="基础环境" required>
              <select value={selectedChoice?.value ?? ""} onChange={(event) => chooseEnvironment(event.target.value)} disabled={choices.length === 0}>
                <option value="">{choices.length === 0 ? "没有可用基础环境" : "选择基础环境"}</option>
                {choices.map((choice) => <option key={choice.key} value={choice.value}>{choice.label}</option>)}
              </select>
            </Field>
          </div>
        </Section>
        <Section title="账号额度">
          <p className="muted small">账号 CPU 可用 {me?.usage.effective.cpu_millicores != null ? `${(me.usage.effective.cpu_millicores / 1000).toFixed(2)} vCPU` : "未知"} · 内存可用 {me?.usage.effective.memory_bytes != null ? formatBytes(me.usage.effective.memory_bytes) : "未知"}</p>
        </Section>
        {canCreate ? <a className="btn btn-primary" href={templateUrl}>在 Coder 中创建</a> : <button className="btn btn-primary" disabled>在 Coder 中创建</button>}
      </>
    );
  }

  return (
    <>
      {header}
      {!allowed ? (
        <Alert tone="warning" title={access.kind === "planned" ? "授权尚未生效" : access.kind === "expired" ? "授权已到期" : "尚未获得该等级授权"}>
          {access.kind === "planned" ? "当前授权还未生效，请等待生效时间。" : access.kind === "expired" ? "授权已到期，请重新申请。" : "请先在资源池申请并等待管理员审批；未获授权的创建会被 Policy 拒绝。"}
        </Alert>
      ) : null}
      <Section title="GPU 配置">
        <div className="form-grid">
          <Field label="型号" required>
            <select value={typeId} onChange={(event) => chooseModel(event.target.value)} disabled={models.length === 0}>
              <option value="">选择型号</option>
              {models.map((type) => <option key={type.type_id} value={type.type_id} disabled={blocked(type)}>{type.product_name}{type.available != null ? ` · 可用 ${type.available}` : " · 容量未知"}</option>)}
            </select>
          </Field>
          <Field label="基础环境" required>
            <select value={selectedChoice?.value ?? ""} onChange={(event) => chooseEnvironment(event.target.value)} disabled={!selected || choices.length === 0}>
              <option value="">{!selected ? "先选择型号" : choices.length === 0 ? "没有兼容环境" : "选择基础环境"}</option>
              {choices.map((choice) => (
                <option key={choice.key} value={choice.value} disabled={choice.maxGpuCards < effectiveCount}>{choice.label}</option>
              ))}
            </select>
          </Field>
          <Field label="整卡数量" hint={`该池剩余 ${remainingCards} 张；型号跨节点可用 ${capacity ?? "未知"} 张，单节点最多 ${selected?.max_single_node ?? "未知"} 张，模板最多 ${templateMax} 张。`} required>
            <select value={effectiveCount} onChange={(event) => setGpuCount(Number(event.target.value))} disabled={!selected || maxCards === 0}>
              {Array.from({ length: maxCards }, (_, index) => index + 1).map((count) => <option key={count} value={count}>{count} 张</option>)}
            </select>
          </Field>
        </div>
        {selected ? <p className="muted small">{selected.product_name} · 显存 {selected.visible_memory_bytes ? formatBytes(selected.visible_memory_bytes) : selected.nominal_memory_bytes ? formatBytes(selected.nominal_memory_bytes) : "未提供"} · 整卡 1 张 · {selected.available} 张可用</p> : null}
        {authz.data && remainingCards === 0 ? <Alert tone="warning" title="没有剩余卡额度">当前授权有效期内的卡已占满；停止工作区释放后刷新页面，或等待授权到期/重新申请。</Alert> : null}
        {selected && choices.length === 0 ? <Alert tone="warning" title="没有兼容环境">该型号没有服务端登记的可创建环境版本；不会用名称猜测兼容性。</Alert> : null}
        {selected && choices.length > 0 && selectableChoices.length === 0 ? <Alert tone="warning" title="没有匹配当前卡数的环境">当前卡数没有可用的基础环境。</Alert> : null}
      </Section>
      <Section title="账号额度">
        <p className="muted small">账号 CPU 可用 {me?.usage.effective.cpu_millicores != null ? `${(me.usage.effective.cpu_millicores / 1000).toFixed(2)} vCPU` : "未知"} · 内存可用 {me?.usage.effective.memory_bytes != null ? formatBytes(me.usage.effective.memory_bytes) : "未知"}</p>
        <p className="muted small">账号 GPU：基础 {poolView?.base_cards ?? poolView?.account_limit_cards ?? "未知"} 张 + 额外 {poolView?.extra_cards ?? 0} 张 = 有效上限 {poolView?.effective_limit_cards ?? poolView?.account_limit_cards ?? "未知"} 张 · 已占 {poolView ? poolView.account_used_cards + poolView.account_reserved_cards : "未知"} 张 · 可用 {poolView ? accountAvailable : "未知"} 张</p>
        <p className="muted small">本等级授权：上限 {authItem?.allowed_cards ?? granted} 张 · 已占 {authItem?.used_cards ?? 0} 张 · 剩余 {remainingCards} 张{poolView?.extra_valid_until ?? authItem?.valid_until ? ` · 额外额度到期 ${formatDateTime(poolView?.extra_valid_until ?? authItem?.valid_until ?? "")}` : ""}</p>
      </Section>
      {canCreate ? <a className="btn btn-primary" href={templateUrl}>在 Coder 中创建</a> : <button className="btn btn-primary" disabled>在 Coder 中创建</button>}
    </>
  );
}
