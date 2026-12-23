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
    case "approve": return "批准后仅上传者本人可用；节点准备完成后才会变为可用。";
    case "reject": return "拒绝后上传者会看到原因，可重新导入。";
    case "publish": return "公开后所有成员都能在创建工作区时看到并使用此镜像；上传者已明确同意公开。";
    case "revoke": return "撤销后本人及所有公开使用者都不能再用它新建或重启工作区；正在运行的工作区不会自动停止。";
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
  const items = images.data?.items ?? [];
  const hasUpdating = items.some((item) => ["checking", "preparing"].includes(item.status));

  useEffect(() => {
    if (!enabled || !hasUpdating) return;
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") images.reload(); }, 3000);
    return () => window.clearInterval(timer);
  }, [enabled, hasUpdating, images.reload]);

  if (!enabled) return null;

  const open = (item: PersonalImage, action: PersonalImageAdminAction) => {
    setTarget({ item, action });
    setReason("");
    setError(null);
  };
  const close = () => { if (!busy) { setTarget(null); setError(null); } };
  const requiresReason = target?.action === "reject" || target?.action === "revoke";
  const confirmDisabled = !target || busy || !target.item.digest || (requiresReason && !reason.trim());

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
      <Section title="个人镜像审核" description="查看全部成员、来源、检查结果与完整摘要；批准与公开分开。">
        {images.loading && !images.data ? <Skeleton lines={4} /> : null}
        {images.error ? <ErrorState error={images.error} onRetry={images.reload} /> : null}
        {images.data && items.length === 0 ? <EmptyState title="没有个人镜像" /> : null}
        {items.map((item) => {
          const checksFailed = (item.checks ?? []).some((check) => !check.ok);
          return (
            <article className="node-card" key={item.id}>
              <header className="node-head">
                <div>
                  <h3>{item.name}</h3>
                  <p className="muted small">{item.owner_label ?? item.owner_id ?? "未知成员"} · {item.owner_id ?? "—"} · {poolLabel(item.pool)} · {sourceLabel(item.source)}</p>
                </div>
                <div className="node-badges">
                  <Pill tone={personalImageStatusTone(item.status)}>{personalImageStatusLabel(item.status)}</Pill>
                  <Pill tone={item.visibility === "public" ? "success" : "neutral"}>{item.visibility === "public" ? "已公开" : "私有"}</Pill>
                </div>
              </header>
              <p className="muted small">上传者{item.allow_public === true ? "已同意公开" : "未同意公开"} · {item.reference ? `引用：${item.reference}` : "来源：上传文件"} · 大小：{item.size_bytes == null ? "—" : formatBytes(item.size_bytes)}</p>
              {item.digest ? <p className="muted small digest">摘要：<span className="mono">{item.digest}</span></p> : <p className="muted small">摘要尚未生成。</p>}
              {checksFailed ? <Alert tone="warning" title="检查未全部通过">存在未通过的检查，请核实后再处理。</Alert> : null}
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
              {item.reason ? <p className="muted small">原因：{item.reason}</p> : null}
              <div className="form-actions">
                {item.status === "pending" && item.visibility === "private" && !checksFailed && Boolean(item.checks?.length) ? <button type="button" className="btn btn-small btn-primary" onClick={() => open(item, "approve")}>批准</button> : null}
                {item.status === "pending" ? <button type="button" className="btn btn-small btn-danger" onClick={() => open(item, "reject")}>拒绝</button> : null}
                {!capabilities.data?.private_only && item.status === "ready" && item.allow_public === true ? <button type="button" className="btn btn-small btn-primary" onClick={() => open(item, "publish")}>公开</button> : null}
                {!capabilities.data?.private_only && item.status === "ready" && item.allow_public !== true ? <span className="muted small">上传者未同意公开，不能公开。</span> : null}
                {item.status !== "revoked" ? <button type="button" className="btn btn-small btn-ghost" onClick={() => open(item, "revoke")}>撤销</button> : null}
              </div>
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
          {target.item.digest ? <p className="muted small digest">摘要：<span className="mono">{target.item.digest}</span></p> : <p className="muted small">摘要尚未生成，无法提交审核。</p>}
          <Field label="原因" required={requiresReason}>
            <textarea rows={3} maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </Field>
          {error ? <Alert tone="danger" title="审核未完成">{personalImageErrorMessage(error)}</Alert> : null}
        </Modal>
      ) : null}
    </>
  );
}
