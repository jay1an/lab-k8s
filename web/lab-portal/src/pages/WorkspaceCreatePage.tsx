import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../api";
import { activeGrantCount } from "../api/gpu";
import type { GPUAuthorizationView } from "../api/gpu";
import type { Environment, GPUTierAvailability, GPUType, WorkspaceImage } from "../api/environments";
import { r15Client } from "../api/r15-adapter";
import { Alert, ErrorState, Field, PageHeader, Skeleton } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { useVisibleMeRefresh } from "../hooks/useVisibleMeRefresh";
import { formatBytes } from "../lib/format";
import { cpuCreationBlocker, poolAccess } from "../lib/pool_access";
import {
  buildWorkspaceUrl, clearLaunch, hasLaunch, matchesChoice, requestedImage,
  dedupeWorkspaceImages,
  legacyChoices,
  poolFromQuery,
  workspaceImageChoices,
  type WorkspaceChoice,
  type WorkspacePool,
} from "../lib/workspace_catalog";
import { usePortal } from "../portal/PortalProvider";

import { ArrowUpRight, ChevronLeft, Cpu, ListChecks, LoaderCircle, Play, Shuffle, SquareTerminal } from 'lucide-react'
import { actionError, autoStopOptions, checkSize, createWorkspace, nameProblem, sameSiteCoder } from '../api/coderWorkspaces'
import { OccupiedWorkspaces } from '../components/OccupiedWorkspaces'
import { useTrainingAccess } from '../portal/TrainingAccess'
import './setup.css'

function suggestName() {
  const random = window.crypto.getRandomValues(new Uint8Array(3))
  return 'dev-' + Array.from(random, n => n.toString(16).padStart(2, '0')).join('')
}

type ImagesState = { mode: "new"; items: WorkspaceImage[] } | { mode: "legacy" };
type GPUTypeList = { items: GPUType[]; tiers?: Record<string, GPUTierAvailability> };
type EnvironmentList = { items: Environment[] };

function isMissingEndpoint(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 405 || error.status === 501);
}

export function WorkspaceCreatePage() {
  const { api, me, reload, releasing } = usePortal();
  useVisibleMeRefresh();
  const training = useTrainingAccess();
  const navigate = useNavigate();
  const [name, setName] = useState(suggestName);
  const [cpu, setCpu] = useState("1");
  const [memory, setMemory] = useState("2");
  const [failure, setFailure] = useState("");
  const [pending, setPending] = useState(false);
  const inflight = useRef<AbortController | null>(null);
  useEffect(() => () => inflight.current?.abort(), [api, me?.subject.coder_user_id]);
  const [params, setParams] = useSearchParams();
  const pool = poolFromQuery(params.get("pool"));
  const requestedPersonalId = (params.get("personal_image_id") ?? "").trim();
  const client = r15Client(api);
  const [typeId, setTypeId] = useState("");
  const [choiceValue, setChoiceValue] = useState("");
  const [gpuCount, setGpuCount] = useState(1);
  const [stopHours, setStopHours] = useState(0);
  useEffect(() => { setStopHours(0) }, [pool]);
  const [selectionLost, setSelectionLost] = useState(false);
  const [lostReason, setLostReason] = useState<"intent-missing" | "intent-model" | "intent-count" | null>(null);
  const intentActive = hasLaunch(params);
  const previousPool = useRef(pool);
  const autoEnvContext = `${pool}|${typeId}|${gpuCount}`;
  const lastAutoContext = useRef(autoEnvContext);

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
  const cards = pool === 'gpu-standard' ? me?.usage.effective.gpu_standard : pool === 'gpu-premium' ? me?.usage.effective.gpu_premium : 0;

  const types = useAsync<GPUTypeList>(() => {
    if (pool === "cpu" || workspaceImages.error || mode === undefined) return Promise.resolve({ items: [], tiers: {} });
    return client.listGPUTypes();
  }, [api, pool, mode, workspaceImages.error, cards]);

  const envs = useAsync<EnvironmentList>(() => {
    if (mode !== "legacy" || pool === "cpu" || workspaceImages.error) return Promise.resolve({ items: [] });
    return client.listEnvironments();
  }, [api, mode, pool, workspaceImages.error]);

  const authz = useAsync<GPUAuthorizationView | null>(() => {
    if (pool === "cpu" || workspaceImages.error) return Promise.resolve(null);
    return api.getGpuAuthorizations ? api.getGpuAuthorizations() : Promise.resolve(null);
  }, [api, pool, workspaceImages.error, cards]);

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

  const intendedImage = useMemo(() => {
    if (!intentActive || workspaceImages.data?.mode !== "new") return null;
    return requestedImage(params, workspaceImages.data.items);
  }, [intentActive, params, workspaceImages.data]);

  const tier = pool === "gpu-premium" ? "premium" : "standard";
  const models = (types.data?.items ?? []).filter((type) => type.tier === tier);
  const selected = models.find((type) => type.type_id === typeId) ?? null;
  const blocked = (type: GPUType) => !type.schedulable || !type.capacity_known || !type.whole_card || type.mixed_card_node || type.available === null || type.available <= 0;
  const selectableModels = models.filter((type) => !blocked(type));
  const intendedModel = intendedImage && intendedImage.pool === pool
    ? models.find((type) => !blocked(type) && intendedImage.gpu_type_ids.includes(type.type_id)) ?? null
    : null;
  const autoModelId = intendedModel
    ? intendedModel.type_id
    : selectableModels.length === 1
      ? selectableModels[0].type_id
      : "";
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
  const allowed = !!me?.pools.find(item => item.id === pool && item.open) && me.subject.status === "active" && (access.allowed || baseAllowed);

  const selectableChoices = useMemo(
    () => (pool === "cpu" ? choices : choices.filter((choice) => choice.maxGpuCards >= effectiveCount)),
    [choices, pool, effectiveCount],
  );
  const selectedChoice = selectableChoices.find((choice) => choice.value === choiceValue) ?? null;
  const defaultChoices = selectableChoices.filter((choice) => choice.default);
  const officialChoices = selectableChoices.filter((choice) => choice.kind !== "personal");
  const officialDefaults = officialChoices.filter((choice) => choice.default);
  const autoChoice = officialChoices.length > 0
    ? officialChoices.length === 1
      ? officialChoices[0]
      : officialDefaults.length === 1
        ? officialDefaults[0]
        : null
    : selectableChoices.length === 1
      ? selectableChoices[0]
      : defaultChoices.length === 1
        ? defaultChoices[0]
        : null;
  const autoValue = autoChoice?.value ?? "";
  const choiceSignature = selectableChoices
    .map((choice) => `${choice.value}:${choice.templateSlug}:${choice.environment}:${choice.maxGpuCards}:${choice.default ? 1 : 0}:${choice.label}:${choice.kind}:${choice.personalImageId ?? ""}`)
    .join("|");

  const cpuPool = me?.pools.find((item) => item.id === "cpu");
  const cpuBlocker = pool === "cpu" ? cpuCreationBlocker(me, cpuPool) : null;
  const cpuBlockerAction = cpuBlocker?.includes("个人盘")
    ? <Link className="btn btn-small btn-secondary" to="/storage">查看个人磁盘</Link>
    : cpuBlocker?.includes("审批")
      ? <Link className="btn btn-small btn-secondary" to="/requests/new?pool=cpu">申请</Link>
      : undefined;

  useEffect(() => {
    if (previousPool.current === pool) return;
    previousPool.current = pool;
    setTypeId("");
    setChoiceValue("");
    setGpuCount(1);
    setSelectionLost(false);
    setLostReason(null);
  }, [pool]);

  useEffect(() => {
    setTypeId((current) => {
      if (current && models.some((type) => type.type_id === current && !blocked(type))) return current;
      return autoModelId;
    });
  }, [pool, modelSignature, autoModelId]);

  useEffect(() => {
    if (intentActive) return;
    const contextChanged = lastAutoContext.current !== autoEnvContext;
    lastAutoContext.current = autoEnvContext;
    if (choiceValue && selectableChoices.some((choice) => choice.value === choiceValue)) {
      if (selectionLost) setSelectionLost(false);
      return;
    }
    if (choiceValue && !contextChanged) {
      setSelectionLost(true);
      setChoiceValue("");
      return;
    }
    if (!contextChanged && selectionLost) return;
    setSelectionLost(false);
    setChoiceValue(autoValue);
  }, [autoEnvContext, choiceSignature, autoValue, choiceValue, selectionLost, intentActive]);

  useEffect(() => {
    if (!intentActive) return;
    if (workspaceImages.error || workspaceImages.loading || mode === undefined) return;
    if (pool !== "cpu") {
      if (types.error || authz.error || (mode === "legacy" && envs.error)) return;
      if (types.loading || authz.loading || (mode === "legacy" && envs.loading)) return;
    }
    const fail = (reason: "intent-missing" | "intent-model" | "intent-count") => {
      setChoiceValue((value) => (value ? "" : value));
      setSelectionLost(true);
      setLostReason((current) => (current === reason ? current : reason));
    };
    if (mode !== "new" || !intendedImage || intendedImage.pool !== pool) {
      fail("intent-missing");
      return;
    }
    if (pool !== "cpu") {
      const targetModels = models.filter((type) => !blocked(type) && intendedImage.gpu_type_ids.includes(type.type_id));
      if (targetModels.length === 0) {
        fail("intent-model");
        return;
      }
      if (!typeId) {
        if (autoModelId && targetModels.some((type) => type.type_id === autoModelId)) return;
        fail("intent-model");
        return;
      }
      if (!targetModels.some((type) => type.type_id === typeId)) {
        fail("intent-model");
        return;
      }
    }
    const targetBase = choices.find((choice) => matchesChoice(choice, intendedImage));
    if (!targetBase) {
      fail("intent-missing");
      return;
    }
    const targetSelectable = selectableChoices.find((choice) => matchesChoice(choice, intendedImage));
    if (!targetSelectable) {
      fail("intent-count");
      return;
    }
    if (choiceValue !== targetSelectable.value) setChoiceValue(targetSelectable.value);
    setSelectionLost(false);
    setLostReason(null);
  }, [intentActive, requestedPersonalId, workspaceImages.error, workspaceImages.loading, workspaceImages.data, mode, pool, envs.loading, envs.error, types.loading, types.error, authz.loading, authz.error, intendedImage, autoModelId, typeId, choices, selectableChoices, choiceValue, modelSignature]);

  const choosePool = (next: WorkspacePool) => {
    if (next === pool) return;
    const nextParams = new URLSearchParams(params);
    nextParams.set("pool", next);
    if (!requestedPersonalId) clearLaunch(nextParams);
    setParams(nextParams, { replace: true });
    setTypeId("");
    setChoiceValue("");
    setGpuCount(1);
    setSelectionLost(false);
    setLostReason(null);
  };

  const chooseGpu = () => {
    if (pool === "cpu") choosePool("gpu-standard");
  };

  const chooseModel = (value: string) => {
    const model = models.find((type) => type.type_id === value);
    if (value && (!model || blocked(model))) {
      setTypeId("");
      setChoiceValue("");
      setGpuCount(1);
      setSelectionLost(false);
      setLostReason(null);
      return;
    }
    setTypeId(value);
    setChoiceValue("");
    setGpuCount(1);
    setSelectionLost(false);
    setLostReason(null);
  };

  const chooseChoice = (value: string) => {
    setLostReason(null);
    const nextParams = new URLSearchParams(params);
    clearLaunch(nextParams);
    if (!value) {
      setParams(nextParams, { replace: true });
      setChoiceValue("");
      setSelectionLost(false);
      return;
    }
    const choice = choices.find((item) => item.value === value);
    if (!choice || (pool !== "cpu" && choice.maxGpuCards < effectiveCount)) {
      setParams(nextParams, { replace: true });
      setChoiceValue("");
      setSelectionLost(false);
      return;
    }
    if (choice.kind === "personal" && choice.personalImageId) {
      nextParams.set("personal_image_id", choice.personalImageId);
    }
    setParams(nextParams, { replace: true });
    setChoiceValue(value);
    setSelectionLost(false);
  };

  useEffect(() => { setFailure("") }, [cpu, memory, name, pool, typeId, gpuCount, choiceValue, stopHours]);
  const canCreate = pool === "cpu"
    ? mode === "new" && !cpuBlocker && selectedChoice !== null
    : allowed && selected !== null && selectedChoice !== null && maxCards > 0 && capacity !== null && capacity >= effectiveCount;
  const templateUrl = selectedChoice ? buildWorkspaceUrl(selectedChoice, typeId, effectiveCount) : "";
  const title = pool === "cpu" ? "创建 CPU 工作区" : `创建${pool === "gpu-premium" ? "高级" : "标准"} GPU 工作区`;
  const selectionLostAlert = selectionLost
    ? lostReason === "intent-missing"
      ? { title: requestedPersonalId ? "该个人镜像不可用" : "所选环境已更新或下线", body: "请选择其他镜像。" }
      : lostReason === "intent-model"
        ? { title: "当前型号不支持该镜像", body: "请切换型号或镜像。" }
        : lostReason === "intent-count"
          ? { title: "当前卡数不支持该镜像", body: "请调整整卡数量或镜像。" }
          : { title: "所选环境已不可用", body: "请重新选择。" }
    : null;


  const owner = me?.subject.coder_user_id ?? "";
  const gpu = pool !== "cpu";
  const legacy = mode === "legacy";
  const available = me?.usage.effective;
  const permitted = sameSiteCoder(api, owner) && pool !== "gpu-premium" && !legacy;
  const image = workspaceImages.data?.mode === "new" && selectedChoice
    ? workspaceImages.data.items.find(item => item.template_slug === selectedChoice.templateSlug &&
        item.environment === selectedChoice.environment && item.pool === pool &&
        item.personal_image_id === selectedChoice.personalImageId)
    : undefined;
  const size = me && permitted && !cpuBlocker && (!gpu || allowed) ? checkSize(cpu, memory, me) : undefined;
  const sizeIssue = size?.message;
  const nameIssue = nameProblem(name);
  const ready = !pending && canCreate && image && !nameIssue && !sizeIssue && !selectionLost &&
    (!intentActive || image === intendedImage);
  const maySubmit = permitted && ready;
  const gpuError = !gpu ? null : types.error ?? (legacy ? envs.error : null) ?? authz.error;
  const error = workspaceImages.error ?? gpuError;
  const retry = workspaceImages.error ? workspaceImages.reload : types.error ? types.reload : legacy && envs.error ? envs.reload : authz.reload;
  const loading = workspaceImages.loading || !mode || (gpu && (types.loading || (legacy && envs.loading) || authz.loading));
  const maxCPU = available?.cpu_millicores == null ? "未知" : available.cpu_millicores / 1000 + " 核";
  const maxMemory = available?.memory_bytes == null ? "未知" : available.memory_bytes === 0 ? "0 GiB" : formatBytes(available.memory_bytes);
  const publish = async () => {
    if (!maySubmit || !image || inflight.current || error || loading) return;
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setPending(true);
    setFailure("");
    try {
      const workspace = await createWorkspace(api, owner, {
        name, image, cpu, memory, count: gpu ? effectiveCount : 0, typeId: gpu ? typeId : "",
        autoStopHours: pool === "gpu-standard" ? stopHours : 0,
      }, ctrl.signal);
      if (!ctrl.signal.aborted) {
        navigate("/workspaces?selected=" + workspace.id, { replace: true, state: {
          creating: workspace.id, scheduleUnconfirmed: workspace.scheduleUnconfirmed,
        } });
        reload();
      }
    } catch (e) {
      if (!ctrl.signal.aborted) {
        setFailure(actionError(e));
        setPending(false);
        inflight.current = null;
      }
    }
  };
  const approvedPool = me?.pools.find(item => item.id === pool);
  const premium = me?.pools.find(item => item.id === "gpu-premium");
  const jobs = training.enabled;
  const fallbackUrl = !gpu && legacy ? "/templates" : templateUrl;
  const legacyCpu = legacy && !gpu;
  const showOfficial = !sizeIssue && !(pool === "gpu-standard" && stopHours) && !pending && !selectionLost && (legacyCpu ? !intentActive && !cpuBlocker : canCreate &&
    (!intentActive || matchesChoice(selectedChoice, intendedImage)));
  const emptyModels = gpu && models.length === 0;
  const noFree = gpu && !emptyModels && !selectableModels.length;
  return <div className="setup">
    <Link className="setup-back" to="/workspaces"><ChevronLeft />我的工作区</Link>
    <PageHeader title={title} />
    <div className="setup-grid">
      <div className="desk-panel setup-form">
        <div role="group" aria-label="工作区类型" className={'setup-kind' + (jobs ? ' with-jobs' : '')}>
          <button type="button" aria-label="CPU" aria-pressed={!gpu} disabled={pending} onClick={() => choosePool("cpu")}>
            <SquareTerminal /><span>CPU 工作区<small>日常开发</small></span>
          </button>
          {jobs && <Link to="/training/new" aria-disabled={pending} tabIndex={pending ? -1 : 0}
            onClick={e => { if (pending) e.preventDefault() }}>
            <ListChecks /><span>GPU 任务<small>跑完即释放</small></span>
          </Link>}
          <button type="button" aria-label="GPU" aria-pressed={gpu} disabled={pending} onClick={chooseGpu}>
            <Cpu /><span>GPU 工作区<small>独占显卡</small></span>
          </button>
        </div>
        {gpu && (premium?.open || pool === "gpu-premium") && <div className="chip-row" role="group" aria-label="GPU 池">
          <button type="button" disabled={pending} className={`chip${pool === "gpu-standard" ? " chip-active" : ""}`}
             aria-pressed={pool === "gpu-standard"} onClick={() => choosePool("gpu-standard")}>标准</button>
          <button type="button" disabled={pending} className={`chip${pool === "gpu-premium" ? " chip-active" : ""}`}
             aria-pressed={pool === "gpu-premium"} onClick={() => choosePool("gpu-premium")}>高级</button>
        </div>}
        {selectionLostAlert && <Alert tone="warning" title={selectionLostAlert.title}>{selectionLostAlert.body}</Alert>}
        {error ? <ErrorState error={error} onRetry={retry} /> : loading ? <Skeleton lines={4} /> : <>
          {cpuBlocker && <Alert tone="warning" title="暂时无法创建 CPU 工作区" action={cpuBlockerAction}>{cpuBlocker}</Alert>}
          {gpu && !approvedPool?.open ? <Alert tone="warning" title="该资源池暂未开放" /> :
            gpu && !allowed ? <Alert tone="warning"
              title={access.kind === "planned" ? "授权尚未生效" : access.kind === "expired" ? "授权已到期" : "尚未获得该等级授权"}
              action={access.kind === "planned" ? undefined : <Link className="btn btn-small btn-secondary"
                to={`/requests/new?pool=${encodeURIComponent(pool)}`}>{access.kind === "expired" ? "重新申请" : "申请"}</Link>}
            /> : null}
          {permitted && <div className="field">
            <label className="field-label" htmlFor="setup-name">工作区名称</label>
            <div className="setup-name">
              <input id="setup-name" autoCapitalize="none" autoComplete="off" spellCheck="false" maxLength={32} value={name}
                onFocus={e => e.currentTarget.select()} disabled={pending} aria-invalid={!!nameIssue}
                onChange={e => setName(e.target.value)} />
              <button type="button" className="btn btn-secondary" aria-label="换个名称" title="换个名称" disabled={pending}
                onClick={() => setName(suggestName())}><Shuffle /></button>
            </div>
            {nameIssue && <small className="danger-text">{nameIssue}</small>}
          </div>}
          {gpu && <div className="setup-resources setup-cards">
            <Field label="显卡型号">
              <select aria-label="显卡型号" value={typeId} onChange={e => chooseModel(e.target.value)} disabled={pending || emptyModels}>
                <option value="">{emptyModels ? "暂无型号" : "选择型号"}</option>
                {models.map(type => <option key={type.type_id} value={type.type_id} disabled={blocked(type)}>
                  {type.product_name}{blocked(type) ? " · 暂不可用" : ""}
                </option>)}
              </select>
            </Field>
            <Field label="整卡数量" hint={selected && selected.visible_memory_bytes
              ? "每张可见显存 " + formatBytes(selected.visible_memory_bytes) : undefined}>
              <select aria-label="整卡数量" value={effectiveCount} onChange={e => setGpuCount(Number(e.target.value))}
                disabled={pending || !selected || !maxCards}>
                {!maxCards && <option value="">无可用额度</option>}
                {Array.from({ length: maxCards }, (_, i) => i + 1).map(count => <option key={count} value={count}>{count} 张</option>)}
              </select>
            </Field>
          </div>}
          {!legacyCpu && <Field label="基础环境">
            <select aria-label="基础环境" value={selectedChoice?.value ?? ""} onChange={e => chooseChoice(e.target.value)}
                disabled={pending || (gpu && !selected) || !choices.length}>
              <option value="">{gpu && !selected ? "先选择型号" : choices.length ? "选择基础环境" : "没有可用环境"}</option>
              {choices.map(choice => <option key={choice.key} value={choice.value} disabled={gpu && choice.maxGpuCards < effectiveCount}>
                {choice.label}
              </option>)}
            </select>
          </Field>}
          {gpu && approvedPool?.open && allowed && remainingCards === 0 ? <>
              <Alert tone="warning" title="没有剩余卡额度"
                action={<Link to="/workspaces" target="_blank" rel="noopener noreferrer">查看工作区</Link>} />
              {!size?.occupied && <OccupiedWorkspaces gpuOnly />}
            </> : noFree && allowed ? <Alert action={jobs && pool === 'gpu-standard' ?
                <Link to="/training/new">提交排队任务</Link> :
                <button type="button" className="btn btn-small" onClick={types.reload}>刷新</button>}>
              暂时没有空闲显卡。</Alert> :
            !legacyCpu && (!gpu || selected) && !choices.length ? <Alert tone="warning" title="没有可用基础环境" /> :
            gpu && selected && choices.length > 0 && !selectableChoices.length ? <Alert tone="warning" title="卡数不可用" /> : null}
          {permitted && <div className="setup-resources">
            <Field label="CPU（核）"><input aria-label="CPU（核）" type="number" min={0.001} step={0.001} disabled={pending}
              value={cpu} onChange={e => setCpu(e.target.value)} /></Field>
            <Field label="内存（GiB）"><input aria-label="内存（GiB）" type="number" min={0.001} step={0.001} disabled={pending}
              value={memory} onChange={e => setMemory(e.target.value)} /></Field>
          </div>}
          {permitted && pool === "gpu-standard" && allowed && <Field label="自动停止"
            hint={stopHours ? '使用中可能顺延。仅运行后台脚本时，到点会中断。' : undefined}>
            <select aria-label="自动停止" value={stopHours} disabled={pending} onChange={e => setStopHours(Number(e.target.value))}>
              <option value="0">手动停止</option>
              {autoStopOptions.map(h => <option key={h} value={h}>启动 {h} 小时后</option>)}
            </select>
          </Field>}
          {sizeIssue && releasing?.length ? <small role="status">正在核对额度…</small> :
            sizeIssue && <>
              <Alert tone="warning" action={size?.occupied ?
                <Link to="/workspaces" target="_blank" rel="noopener noreferrer">全部工作区</Link> : null}>{sizeIssue}</Alert>
              {size?.occupied && <OccupiedWorkspaces />}
            </>}
        </>}
      </div>
      <aside className="setup-side">
        <section className="desk-panel">
          <h2>当前可用</h2>
          <dl>
            <div><dt>CPU</dt><dd>{maxCPU}</dd></div>
            <div><dt>内存</dt><dd>{maxMemory}</dd></div>
            {gpu && !error && !loading && <div><dt>GPU</dt><dd title={poolView ? `基础 ${poolView.base_cards ?? poolView.account_limit_cards ?? "未知"} 张 + 额外 ${poolView.extra_cards ?? 0} 张` : undefined}>{remainingCards} 张</dd></div>}
            {me?.home?.quota.configured && <div><dt>个人盘总容量</dt><dd>{formatBytes(me.home.quota.hard_limit_bytes ?? me.usage.limits.home_bytes)}</dd></div>}
          </dl>
          {!error && !loading && <div className="setup-actions">
            {failure && <Alert tone="danger" action={<Link to="/workspaces">查看工作区</Link>}>{failure}</Alert>}
            {permitted && <button type="button" className="btn btn-primary" disabled={!maySubmit} onClick={() => void publish()}>
              {pending ? <><LoaderCircle className="spinning" />正在提交</> : <><Play />创建并启动</>}
            </button>}
            {showOfficial ? <a href={fallbackUrl} className={permitted ? "btn btn-ghost" : "btn btn-primary"}>在 Coder 中创建<ArrowUpRight /></a>
              : !permitted && <button type="button" disabled className="btn btn-primary">在 Coder 中创建</button>}
          </div>}
        </section>
      </aside>
    </div>
  </div>;
}
