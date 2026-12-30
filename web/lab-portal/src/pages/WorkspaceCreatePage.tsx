import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../api";
import type { GPUAuthorizationView } from "../api/gpu";
import type { Environment, GPUTierAvailability, GPUType, WorkspaceImage } from "../api/environments";
import { Alert, ErrorState, Field, PageHeader, Skeleton } from "../components/ui";
import { CreditEstimate } from "../components/CreditEstimate";
import { useAsync } from "../hooks/useAsync";
import { useVisibleMeRefresh } from "../hooks/useVisibleMeRefresh";
import { formatBytes, formatResourceBytes } from "../lib/format";
import { refreshPortalData } from "../lib/refresh";
import { cpuCreationIssue } from "../lib/pool_access";
import { workspaceCardLimits, singleNodeCards } from "../lib/workspace_capacity";
import {
  buildWorkspaceUrl, clearLaunch, hasLaunch, matchesChoice, requestedImage,
  dedupeWorkspaceImages,
  legacyChoices,
  poolFromQuery,
  workspaceImageChoices,
  type WorkspaceChoice,
  type WorkspacePool,
} from "../lib/workspace_catalog";
import { reconcileSelection, selectEnvironment, selectionFromLink } from "../lib/workspace_selection";
import { usePortal } from "../portal/PortalProvider";
import { useWorkspaceDraft } from "../portal/WorkspaceDraft";

import { ArrowUpRight, ChevronLeft, Cpu, ListChecks, LoaderCircle, Play, RefreshCw, Shuffle, SquareTerminal } from 'lucide-react'
import { actionError, checkSize, createWorkspace, nameProblem, sameSiteCoder, supportsPortalHardware } from '../api/coderWorkspaces'
import { AutoStopField } from '../components/WorkspaceSchedule'
import { WorkspaceApplication } from '../components/WorkspaceApplication'
import { useProjectInstall } from '../portal/ProjectInstall'
import { SelectedEnvironment } from '../components/EnvironmentInspector'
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

function blocked(type: GPUType) {
  return !singleNodeCards(type);
}

export function WorkspaceCreatePage() {
  const { api, me, reload, releasing } = usePortal();
  useVisibleMeRefresh();
  const training = useTrainingAccess();
  const navigate = useNavigate();
  const { initial, remember } = useWorkspaceDraft();
  const [name, setName] = useState(() => initial?.name ?? suggestName());
  const [cpu, setCpu] = useState(initial?.cpu ?? "1");
  const [memory, setMemory] = useState(initial?.memory ?? "2");
  const [failure, setFailure] = useState("");
  const [pending, setPending] = useState(false);
  const inflight = useRef<AbortController | null>(null);
  useEffect(() => () => inflight.current?.abort(), [api, me?.subject.coder_user_id]);
  const [params, setParams] = useSearchParams();
  const pool = poolFromQuery(params.get("pool"));
  const requestedPersonalId = (params.get("personal_image_id") ?? "").trim();
  const [typeId, setTypeId] = useState(initial?.typeId ?? "");
  const [manualSelection, setManualSelection] = useState(() => initial?.selection ?? selectEnvironment());
  const [gpuCount, setGpuCount] = useState(initial?.gpuCount ?? 1);
  const [stopHours, setStopHours] = useState(initial?.stopHours ?? 2);
  const intentActive = hasLaunch(params);
  const previousPool = useRef(pool);
  const autoEnvContext = `${pool}|${typeId}|${gpuCount}`;
  const lastAutoContext = useRef(autoEnvContext);

  const workspaceImages = useAsync<ImagesState>(async () => {
    let response: { items: WorkspaceImage[] } | null;
    try {
      response = await api.listWorkspaceImages?.() ?? null;
    } catch (error) {
      if (isMissingEndpoint(error)) return { mode: "legacy" };
      throw error;
    }
    if (!response) return { mode: "legacy" };
    return { mode: "new", items: dedupeWorkspaceImages(Array.isArray(response.items) ? response.items : []) };
  }, [api]);
  const mode = workspaceImages.data?.mode;
  const cards = pool === 'gpu-standard' ? me?.usage.effective.gpu_standard : pool === 'gpu-premium' ? me?.usage.effective.gpu_premium : 0;

  const types = useAsync<GPUTypeList>(async () => {
    if (pool === "cpu" || workspaceImages.error || mode === undefined) return Promise.resolve({ items: [], tiers: {} });
    return api.listGPUTypes();
  }, [api, pool, mode, workspaceImages.error, cards]);

  const envs = useAsync<EnvironmentList>(async () => {
    if (mode !== "legacy" || pool === "cpu" || workspaceImages.error) return Promise.resolve({ items: [] });
    return api.listEnvironments();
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

  const gpu = pool !== "cpu";
  const legacy = mode === "legacy";
  const gpuError = !gpu ? null : types.error ?? (legacy ? envs.error : null) ?? authz.error;
  const error = workspaceImages.error ?? gpuError;
  const loading = workspaceImages.loading || !mode || (gpu && (types.loading || (legacy && envs.loading) || authz.loading));
  const models = useMemo(() => {
    if (pool === "cpu") return [];
    const tier = pool === "gpu-premium" ? "premium" : "standard";
    return (types.data?.items ?? []).filter(type => type.tier === tier);
  }, [pool, types.data]);
  const selectableModels = useMemo(() => models.filter(type => !blocked(type)), [models]);
  const currentModel = models.find(type => type.type_id === typeId);
  const selected = currentModel && !blocked(currentModel) ? currentModel : null;
  const modelUnavailable = gpu && typeId !== "" && !selected;
  const intendedModel = intendedImage && intendedImage.pool === pool
    ? selectableModels.find(type => intendedImage.gpu_type_ids.includes(type.type_id)) ?? null
    : null;
  const autoModelId = intendedModel
    ? intendedModel.type_id
    : selectableModels.length === 1
      ? selectableModels[0].type_id
      : "";

  const owner = me?.subject.coder_user_id ?? "";
  const portal = sameSiteCoder(api, owner) && pool !== "gpu-premium" && mode === "new";
  const nodeMax = singleNodeCards(currentModel);
  const templateMax = choices.reduce((max, choice) => Math.max(max, choice.maxGpuCards), 0);
  const { access, allowed, remainingCards, poolView, launchLimit, selectionLimit } =
    workspaceCardLimits(me, pool, authz.data, Math.min(nodeMax ?? 0, templateMax), portal);
  const countUnavailable = gpu && selectionLimit > 0 && gpuCount > selectionLimit;

  const selectableChoices = useMemo(
    () => (pool === "cpu" ? choices : choices.filter(choice => choice.maxGpuCards >= gpuCount)),
    [choices, pool, gpuCount],
  );
  // An environment link is a constraint on the current catalog, not a
  // second writer to the user's selection. The URL may still be the old one
  // during a navigation, including the frame after a manual choice.
  const selection = intentActive
    ? selectionFromLink({ image: intendedImage, pool, choices, cards: gpuCount, modelId: typeId })
    : manualSelection;
  const { value: choiceValue, problem: lostReason } = selection;
  const selectionLost = lostReason !== null;
  const selectedChoice = selectableChoices.find((choice) => choice.value === choiceValue) ?? null;

  const keepSetup = (event: MouseEvent<HTMLAnchorElement>) => {
    if (pending) return event.preventDefault();
    remember(event, { pool, name, cpu, memory, typeId, selection, gpuCount, stopHours });
  };
  const cpuPool = me?.pools.find((item) => item.id === "cpu");
  const cpuBlocker = pool === "cpu" ? cpuCreationIssue(me, cpuPool) : null;

  // Pool, model and image must agree before the fields become interactive.
  // A passive effect may run after a student's first change and overwrite it.
  useLayoutEffect(() => {
    if (previousPool.current === pool) return;
    previousPool.current = pool;
    setTypeId("");
    setGpuCount(1);
    setStopHours(2);
    setManualSelection(selectEnvironment());
  }, [pool]);

  useLayoutEffect(() => {
    // Auto-fill an empty form, never replace a model when capacity changes.
    if (!typeId && autoModelId) setTypeId(autoModelId);
  }, [typeId, autoModelId]);

  useLayoutEffect(() => {
    if (loading || error || modelUnavailable) return;
    // The model update above changes the list of compatible images.
    if (gpu && !selected && autoModelId) return;
    const hardwareChanged = lastAutoContext.current !== autoEnvContext;
    lastAutoContext.current = autoEnvContext;
    if (intentActive) return;
    const next = reconcileSelection(manualSelection, selectableChoices, hardwareChanged);
    if (next.value !== manualSelection.value || next.problem !== manualSelection.problem) {
      setManualSelection(next);
    }
  }, [loading, error, modelUnavailable, gpu, selected, autoModelId, autoEnvContext, intentActive,
    manualSelection, selectableChoices]);

  const choosePool = (next: WorkspacePool) => {
    if (next === pool) return;
    const nextParams = new URLSearchParams(params);
    nextParams.set("pool", next);
    if (!requestedPersonalId) clearLaunch(nextParams);
    setParams(nextParams, { replace: true });
  };

  const chooseGpu = () => {
    if (pool === "cpu") choosePool("gpu-standard");
  };

  const chooseModel = (value: string) => {
    setTypeId(selectableModels.some(type => type.type_id === value) ? value : "");
    setGpuCount(1);
    setManualSelection(selectEnvironment());
  };

  const chooseChoice = (value: string) => {
    const choice = selectableChoices.find(item => item.value === value);
    const nextParams = new URLSearchParams(params);
    clearLaunch(nextParams);
    // Only an explicit pick may replace ambiguous pool parameters. Use the
    // visible pool, never the stale value that arrived in the original URL.
    if (nextParams.has("pool")) nextParams.set("pool", pool);
    if (choice?.kind === "personal" && choice.personalImageId) {
      nextParams.set("personal_image_id", choice.personalImageId);
    }
    if (nextParams.toString() !== params.toString()) setParams(nextParams, { replace: true });
    setManualSelection(selectEnvironment(choice?.value));
  };

  useEffect(() => { setFailure("") }, [cpu, memory, name, pool, typeId, gpuCount, choiceValue, stopHours]);
  const canCreate = pool === "cpu"
    ? mode === "new" && !cpuBlocker && selectedChoice !== null
    : allowed && selected !== null && selectedChoice !== null &&
      Number.isInteger(gpuCount) && gpuCount >= 1 && gpuCount <= launchLimit;
  const templateUrl = selectedChoice ? buildWorkspaceUrl(selectedChoice, typeId, gpuCount) : "";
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


  const available = me?.usage.effective;
  const image = workspaceImages.data?.mode === "new" && selectedChoice
    ? workspaceImages.data.items.find(item => item.template_slug === selectedChoice.templateSlug &&
        item.environment === selectedChoice.environment && item.pool === pool &&
        item.personal_image_id === selectedChoice.personalImageId)
    : undefined;
  const install = useProjectInstall(image);
  const requestedCount = gpu ? gpuCount : 0;
  const requestedType = gpu ? typeId : "";
  const permitted = portal &&
    (!image || supportsPortalHardware(image, requestedType, requestedCount));
  const requesting = image && gpu && gpuCount > launchLimit && gpuCount <= selectionLimit;
  const size = me && permitted && !cpuBlocker && (!gpu || allowed) ? checkSize(cpu, memory, me) : undefined;
  const sizeIssue = size?.message;
  const nameIssue = nameProblem(name);
  const ready = !pending && canCreate && image && !nameIssue && !sizeIssue && !selectionLost &&
    (!intentActive || image === intendedImage);
  const maySubmit = permitted && ready;
  const retry = workspaceImages.error ? workspaceImages.reload : types.error ? types.reload : legacy && envs.error ? envs.reload : authz.reload;
  const maxCPU = available?.cpu_millicores == null ? "未知" : available.cpu_millicores / 1000 + " 核";
  const maxMemory = available?.memory_bytes == null ? "未知" : available.memory_bytes === 0 ? "0 GiB" : formatResourceBytes(available.memory_bytes);
  const publish = async () => {
    if (!maySubmit || !image || inflight.current || error || loading) return;
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setPending(true);
    setFailure("");
    try {
      const workspace = await createWorkspace(api, owner, {
        name, image, cpu, memory, count: requestedCount, typeId: requestedType,
        autoStopHours: pool === "gpu-standard" ? stopHours : 0,
      }, ctrl.signal);
      if (!ctrl.signal.aborted) {
        install.created(workspace.id);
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
  const showOfficial = !sizeIssue && !(permitted && gpu && stopHours) && !pending && !selectionLost &&
    (legacyCpu ? !intentActive && !cpuBlocker : canCreate && (!intentActive || matchesChoice(selectedChoice, intendedImage)));
  const emptyModels = gpu && models.length === 0;
  const noFree = gpu && !selectableModels.length;
  const unknownCapacity = typeId ? !!currentModel && nodeMax === null :
    noFree && (emptyModels || models.some(type => singleNodeCards(type) === null));
  const gpuOccupied = !poolView || poolView.account_used_cards > 0 || poolView.account_reserved_cards > 0;
  const capacityWarning = gpu && (countUnavailable || (allowed && remainingCards > 0 && (noFree || modelUnavailable)));
  const showLimit = allowed && remainingCards > 0 && (typeId || noFree) && selectionLimit < remainingCards;
  const refreshCapacity = (
    <button type="button" title="刷新余量" aria-label="刷新余量" onClick={refreshPortalData} disabled={pending}
      className={capacityWarning ? "btn btn-secondary btn-small" : "btn btn-ghost icon-button"}>
      <RefreshCw />{capacityWarning && "刷新余量"}
    </button>
  );
  return <div className="setup">
    <Link className="setup-back" to="/workspaces"><ChevronLeft />我的工作区</Link>
    <PageHeader title={title} actions={gpu && approvedPool?.open && !capacityWarning && !loading && !error ? refreshCapacity : null} />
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
        {!loading && !error && selectionLostAlert && <Alert tone="warning" title={selectionLostAlert.title}>{selectionLostAlert.body}</Alert>}
        {error ? <ErrorState error={error} onRetry={retry} /> : loading ? <Skeleton lines={4} /> : <>
          {cpuBlocker && (cpuBlocker.action === "apply" ?
            <WorkspaceApplication pool="cpu" title={cpuBlocker.message} onLeave={keepSetup} /> :
            <Alert tone="warning" title="暂时无法创建 CPU 工作区" action={cpuBlocker.action === "storage" &&
              <Link className="btn btn-small btn-secondary" to="/storage" onClick={keepSetup}>查看个人磁盘</Link>}>
              {cpuBlocker.message}
            </Alert>)}
          {gpu && !allowed && !requesting && (!approvedPool?.open ? <Alert tone="warning" title="该资源池暂未开放" /> :
            access.kind === "bound" ? <Alert tone="info" title="当前授权仅限原工作区"
              action={<Link to="/workspaces" onClick={keepSetup}>查看工作区</Link>} /> :
            access.kind === "planned" ? <Alert tone="warning" title="授权尚未生效" /> :
            <WorkspaceApplication key={pool} pool={pool} onLeave={keepSetup} expired={access.kind === "expired"}
              title={access.kind === "expired" ? "授权已到期" : "尚未获得该 GPU 池授权"} />)}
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
            <Field label="显卡型号" hint={selected?.visible_memory_bytes
              ? "每张可见显存 " + formatBytes(selected.visible_memory_bytes) : undefined}>
              <select aria-label="显卡型号" value={typeId} onChange={e => chooseModel(e.target.value)}
                disabled={pending || emptyModels} aria-invalid={modelUnavailable || undefined}>
                <option value="">{emptyModels ? "暂无型号" : "选择型号"}</option>
                {modelUnavailable && !currentModel &&
                  <option value={typeId} disabled>原型号已下线</option>}
                {models.map(type => <option key={type.type_id} value={type.type_id} disabled={blocked(type)}>
                  {type.product_name}{blocked(type) ? " · 暂不可用" : ""}
                </option>)}
              </select>
            </Field>
            <Field label="整卡数量">
              <select aria-label="整卡数量" value={typeId ? gpuCount : ""} onChange={e => setGpuCount(Number(e.target.value))}
                disabled={pending || !selected || !selectionLimit} aria-invalid={countUnavailable || undefined}>
                {!typeId && <option value="">先选择型号</option>}
                {typeId && gpuCount > selectionLimit && <option value={gpuCount} disabled>{gpuCount} 张（暂不可用）</option>}
                {Array.from({ length: selectionLimit }, (_, i) => i + 1).map(count => <option key={count} value={count}>{count} 张{count > launchLimit && "（需申请）"}</option>)}
              </select>
            </Field>
          </div>}
          {gpu && selected && !countUnavailable && <CreditEstimate models={[selected.type_id]} count={gpuCount} />}
          {!legacyCpu && <Field label="基础环境">
            <select aria-label="基础环境" value={selectedChoice?.value ?? ""} onChange={e => chooseChoice(e.target.value)}
                disabled={pending || (gpu && !selected) || !choices.length}>
              <option value="">{gpu && !selected ? "先选择型号" : choices.length ? "选择基础环境" : "没有可用环境"}</option>
              {choices.map(choice => <option key={choice.key} value={choice.value} disabled={gpu && choice.maxGpuCards < gpuCount}>
                {choice.label}
              </option>)}
            </select>
          </Field>}
          {image && !loading && !error && <SelectedEnvironment image={image} />}
          {gpu && !requesting && approvedPool?.open && allowed && remainingCards === 0 ? <>
              <Alert tone="warning" title="没有剩余卡额度"
                action={<Link to="/workspaces" target="_blank" rel="noopener noreferrer">查看工作区</Link>} />
              {gpuOccupied && !size?.occupied && <OccupiedWorkspaces gpuOnly />}
            </> : capacityWarning ? <Alert tone="warning" action={refreshCapacity}>
              {unknownCapacity ? "暂时无法确认显卡余量。" :
                noFree ? <>暂时没有空闲显卡。{jobs && pool === "gpu-standard" &&
                <Link to="/training/new">提交排队任务</Link>}</> :
                modelUnavailable ? "所选型号暂不可用，请重新选择。" :
                `当前最多可选 ${selectionLimit} 张，请调整数量。`}
            </Alert> :
            !legacyCpu && (!gpu || selected) && !choices.length ? <Alert tone="warning" title="没有可用基础环境" /> :
            gpu && selected && choices.length > 0 && !selectableChoices.length ? <Alert tone="warning" title="卡数不可用" /> : null}
          {permitted && <div className="setup-resources">
            <Field label="CPU（核）"><input aria-label="CPU（核）" type="number" min={0.001} step={0.001} disabled={pending}
              value={cpu} onChange={e => setCpu(e.target.value)} /></Field>
            <Field label="内存（GiB）"><input aria-label="内存（GiB）" type="number" min={0.001} step={0.001} disabled={pending}
              value={memory} onChange={e => setMemory(e.target.value)} /></Field>
          </div>}
          {permitted && pool === "gpu-standard" && allowed &&
            <AutoStopField hours={stopHours} setHours={setStopHours} disabled={pending} />}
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
            {gpu && !error && !loading && <>
              <div><dt>GPU 剩余额度</dt>
                <dd title={poolView ? `基础 ${poolView.base_cards ?? poolView.account_limit_cards ?? "未知"} 张 + 额外 ${poolView.extra_cards ?? 0} 张` : undefined}>
                  {remainingCards} 张
                </dd>
              </div>
              {showLimit && <div><dt>本次可选 GPU</dt><dd>{unknownCapacity ? "待确认" : `${selectionLimit} 张`}</dd></div>}
            </>}
            {me?.home?.quota.configured && <div><dt>个人盘总容量</dt><dd>{formatResourceBytes(me.home.quota.hard_limit_bytes ?? me.usage.limits.home_bytes)}</dd></div>}
          </dl>
          {!error && !loading && <div className="setup-actions">
            {failure && <Alert tone="danger" action={<Link to="/workspaces">查看工作区</Link>}>{failure}</Alert>}
            {requesting ? <WorkspaceApplication pool={pool} onLeave={keepSetup}
              primaryLabel={remainingCards ? `再申请 ${gpuCount - remainingCards} 张 GPU` : `申请 ${gpuCount} 张 GPU`} /> :
              permitted && <button type="button" className="btn btn-primary" disabled={!maySubmit} onClick={() => void publish()}>
              {pending ? <><LoaderCircle className="spinning" />正在提交</> : <><Play />创建并启动</>}
            </button>}
            {showOfficial ? <a href={fallbackUrl} className={permitted ? "btn btn-ghost" : "btn btn-primary"}>在 Coder 中创建<ArrowUpRight /></a>
              : !requesting && !permitted && <button type="button" disabled className="btn btn-primary">在 Coder 中创建</button>}
          </div>}
        </section>
      </aside>
    </div>
  </div>;
}
