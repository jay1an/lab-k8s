import { useEffect, useRef, useState } from "react";
import type { PersonalImage, PersonalImageAdminAction, PersonalImageCapabilities } from "../api/personal_images";
import { personalImageStatusLabel, personalImageStatusTone } from "../api/personal_images";
import { useAsync } from "../hooks/useAsync";
import { formatBytes } from "../lib/format";
import { personalImageErrorMessage } from "../lib/personal_image_upload";
import { usePortal } from "../portal/PortalProvider";
import { Alert, EmptyState, ErrorState, Field, Modal, Pill, Section, Skeleton } from "./ui";

type ActionTarget = { item: PersonalImage; action: PersonalImageAdminAction };

function poolLabel(pool: string): string {
  return pool === "gpu-standard" ? "标准 GPU" : "CPU";
}

function sourceLabel(source: string): string {
  return source === "registry" ? "仓库" : "上传";
}

function actionTitle(action: PersonalImageAdminAction): string {
  switch (action) {
    case "approve": return "批准个人镜像";
    case "reject": return "拒绝个人镜像";
    case "publish": return "公开个人镜像";
    case "revoke": return "撤销个人镜像";
  }
}

function actionSubmit(action: PersonalImageAdminAction): string {
  switch (action) {
    case "approve": return "批准";
    case "reject": return "拒绝";
    case "publish": return "确认公开";
    case "revoke": return "确认撤销";
  }
}

function actionScope(action: PersonalImageAdminAction): string {
  switch (action) {
    case "approve": return "节点准备完成后，仅上传者本人可用。";
    case "reject": return "拒绝后上传者会看到原因，可重新导入。";
    case "publish": return "上传者已同意公开。公开后，所有成员都能用它创建工作区。";
    case "revoke": return "撤销后，所有人都将无法用它新建或重启工作区。正在运行的工作区不会自动停止。";
  }
}

export function AdminPersonalImagesSection() {
  const { api } = usePortal();
  const capabilities = useAsync<PersonalImageCapabilities | null>(
    () => api.listPersonalImageCapabilities ? api.listPersonalImageCapabilities() : Promise.resolve(null),
    [api],
  );
  const enabled = (capabilities.data?.review_enabled ?? capabilities.data?.enabled) === true && Boolean(api.adminListPersonalImages) && Boolean(api.adminPersonalImageAction);
  const images = useAsync<{ items: PersonalImage[] }>(
    () => enabled && api.adminListPersonalImages ? api.adminListPersonalImages() : Promise.resolve({ items: [] }),
    [api, enabled],
  );
  const [target, setTarget] = useState<ActionTarget | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const actionBusyRef = useRef(false);
  const items = [...(images.error ? [] : images.data?.items ?? [])].sort((a,b) =>
    Number(b.status === "pending") - Number(a.status === "pending"));
  const hasUpdating = items.some((item) => ["checking", "preparing"].includes(item.status));

  useEffect(() => {
    if (!enabled) return;
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") images.reload(); }, hasUpdating ? 3000 : 60000);
    return () => window.clearInterval(timer);
  }, [enabled, hasUpdating, images.reload]);

  if (capabilities.error) return <Section title="个人镜像审核"><ErrorState error={capabilities.error} onRetry={capabilities.reload} /></Section>;
  if (!enabled) return null;

  const open = (item: PersonalImage, action: PersonalImageAdminAction) => {
    setTarget({ item, action });
    setReason("");
    setError(null);
  };
  const close = () => { if (!busy) { setTarget(null); setError(null); } };
  const requiresReason = target?.action === "reject" || target?.action === "revoke";
  const current = target && items.find((item) => item.id === target.item.id);
  const changed = target && (!current || current.status !== target.item.status || current.digest !== target.item.digest ||
    current.visibility !== target.item.visibility || current.allow_public !== target.item.allow_public ||
    (target.action === "publish" && capabilities.data?.private_only) ||
    (target.action === "approve" && (!current.checks?.length || !current.checks.every((check) => check.ok))));
  const confirmDisabled = !target || busy || !target.item.digest || !!changed || (requiresReason && !reason.trim());

  const submit = async () => {
    if (!target || confirmDisabled || !api.adminPersonalImageAction || actionBusyRef.current) return;
    actionBusyRef.current = true;
    setBusy(true);
    setError(null);
    try {
      await api.adminPersonalImageAction(target.item.id, target.action, { digest: target.item.digest ?? "", reason: reason.trim() }, crypto.randomUUID());
      setTarget(null);
      images.reload();
    } catch (failure) {
      setError(failure);
    } finally {
      actionBusyRef.current = false;
      setBusy(false);
    }
  };

  return (
    <>
      <Section title="个人镜像审核">
        {images.loading && !images.data ? <Skeleton lines={4} /> : null}
        {images.error ? <ErrorState error={images.error} onRetry={images.reload} /> : null}
        {!images.error && images.data && items.length === 0 ? <EmptyState title="没有个人镜像" /> : null}
        {items.map((item) => {
          const checksFailed = (item.checks ?? []).some((check) => !check.ok);
          return (
            <article className="image-review" key={item.id}>
              <header className="node-head">
                <div>
                  <h3>{item.name}</h3>
                  <p className="muted small">{item.owner_label || item.owner_id?.slice(0,8) || "未知成员"} · {poolLabel(item.pool)} · {sourceLabel(item.source)}{item.size_bytes != null && " · " + formatBytes(item.size_bytes)}</p>
                </div>
                <div className="node-badges">
                  <Pill tone={personalImageStatusTone(item.status)}>{personalImageStatusLabel(item.status)}</Pill>
                  <Pill tone={item.visibility === "public" ? "success" : "neutral"}>{item.visibility === "public" ? "已公开" : "私有"}</Pill>
                  {item.digest && ["preparing","ready"].includes(item.status) ? <button type="button" className="btn btn-small btn-ghost" onClick={() => open(item, "revoke")}>撤销</button> : null}
                </div>
              </header>
              <details open={checksFailed || item.status === "pending"}>
                <summary>{checksFailed ? "检查未通过" : item.checks?.length ? "已通过 " + item.checks.length + " 项检查" : "检查进度"} · 镜像详情</summary>
                {item.owner_id && <p>上传者 ID　<span className="mono">{item.owner_id}</span></p>}
                {item.reference && <p>{item.reference}</p>}
                {item.digest ? <p className="muted small digest">摘要：<span className="mono">{item.digest}</span></p> : <p className="muted small">摘要尚未生成。</p>}
                {item.checks && item.checks.length > 0 ? (
                  <ul className="plain-list">
                    {item.checks.map((check) => (
                      <li key={check.name}>
                        <Pill tone={check.ok ? "success" : "danger"}>{check.ok ? "通过" : "失败"}</Pill>{" "}
                        <span>{check.name}：{check.message}</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="muted small">尚未返回检查结果。</p>}
              </details>
              {item.reason ? <p className="muted small">原因：{item.reason}</p> : null}
              {(item.status === "pending" || (!capabilities.data?.private_only && item.status === "ready" && item.visibility === "private")) && <div className="form-actions">
                {item.status === "pending" && item.visibility === "private" && !checksFailed && Boolean(item.checks?.length) ? <button type="button" className="btn btn-small btn-primary" onClick={() => open(item, "approve")}>批准</button> : null}
                {item.status === "pending" ? <button type="button" className="btn btn-small btn-danger" onClick={() => open(item, "reject")}>拒绝</button> : null}
                {!capabilities.data?.private_only && item.status === "ready" && item.visibility === "private" && item.allow_public === true ? <button type="button" className="btn btn-small btn-primary" onClick={() => open(item, "publish")}>公开</button> : null}
                {!capabilities.data?.private_only && item.status === "ready" && item.visibility === "private" && item.allow_public !== true ? <span className="muted small">上传者未同意公开，不能公开。</span> : null}
              </div>}
            </article>
          );
        })}
      </Section>
      {target ? (
        <Modal
          title={actionTitle(target.action)}
          description={`${target.item.name} · ${target.item.owner_label ?? target.item.owner_id ?? "未知成员"}`}
          onClose={close}
          footer={<>
            <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>取消</button>
            <button type="button" className={`btn ${target.action === "reject" || target.action === "revoke" ? "btn-danger" : "btn-primary"}`} onClick={submit} disabled={confirmDisabled}>{busy ? "处理中…" : actionSubmit(target.action)}</button>
          </>}
        >
          <Alert tone={target.action === "publish" || target.action === "revoke" ? "warning" : "info"} title="确认范围">
            {actionScope(target.action)}
          </Alert>
          {changed ? <Alert tone="warning" title="镜像状态已变化">请返回列表重新查看。</Alert> : null}
          {target.item.digest ? <p className="muted small digest">摘要：<span className="mono">{target.item.digest}</span></p> : <p className="muted small">摘要尚未生成，无法提交审核。</p>}
          <Field label="原因" required={requiresReason}>
            <textarea rows={3} disabled={busy} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          {error ? <Alert tone="danger" title="审核未完成">{personalImageErrorMessage(error)}</Alert> : null}
        </Modal>
      ) : null}
    </>
  );
}
