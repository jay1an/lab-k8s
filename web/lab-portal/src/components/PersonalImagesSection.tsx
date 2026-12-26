import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { personalImageCanCreate, personalImageStatusLabel, personalImageStatusTone, type PersonalImage, type PersonalImageCapabilities } from "../api/personal_images";
import { useAsync } from "../hooks/useAsync";
import { formatBytes } from "../lib/format";
import { personalImageErrorMessage } from "../lib/personal_image_upload";
import { usePortal } from "../portal/PortalProvider";
import { Alert, EmptyState, ErrorState, Modal, Pill, Section, Skeleton } from "./ui";
import { PersonalImageImportModal, type PersonalImageImportTarget } from "./PersonalImageImportModal";

function sourceLabel(source: string): string {
  return source === "registry" ? "仓库" : "上传";
}

function visibilityLabel(visibility: string): string {
  return visibility === "public" ? "公开" : "仅本人";
}

function poolLabel(pool: string): string {
  return pool === "gpu-standard" ? "标准 GPU" : "CPU";
}

function nextStep(item: PersonalImage): string | null {
  switch (item.status) {
    case "checking": return "正在自动检查，结果会自动更新。";
    case "pending": return "等待管理员审核，结果会自动更新。";
    case "preparing": return "节点准备中，结果会自动更新。";
    case "failed": return "可重试；如仍失败，请重新导入。";
    case "rejected": return "请根据原因修改镜像后重新导入。";
    case "revoked": return "如需要，可重新导入。";
    default: return null;
  }
}

export function PersonalImagesSection() {
  const { api } = usePortal();
  const capabilities = useAsync<PersonalImageCapabilities | null>(
    () => api.listPersonalImageCapabilities ? api.listPersonalImageCapabilities() : Promise.resolve(null),
    [api],
  );
  const enabled = capabilities.data?.enabled === true && Boolean(api.listMyPersonalImages);
  const images = useAsync<{ items: PersonalImage[] }>(
    () => enabled && api.listMyPersonalImages ? api.listMyPersonalImages() : Promise.resolve({ items: [] }),
    [api, enabled],
  );
  const [revoke, setRevoke] = useState<PersonalImage | null>(null);
  const [target, setTarget] = useState<PersonalImageImportTarget | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const items = images.data?.items ?? [];
  const hasUpdating = items.some((item) => ["checking", "pending", "preparing"].includes(item.status));

  useEffect(() => {
    if (!enabled || !hasUpdating) return;
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") images.reload(); }, 3000);
    return () => window.clearInterval(timer);
  }, [enabled, hasUpdating, images.reload]);

  if (!enabled) return null;
  const confirmed = revoke && items.find(item => item.id === revoke.id && item.status === revoke.status &&
    item.visibility === revoke.visibility && item.visibility !== 'public' && item.name === revoke.name);
  const canUpload = capabilities.data?.upload_enabled !== false;

  const runAction = async (item: PersonalImage, action: () => Promise<unknown>) => {
    setBusyId(item.id);
    setActionError(null);
    try {
      await action();
      images.reload();
    } catch (reason) {
      setActionError(reason);
      images.reload();
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <Section title="我的镜像" actions={canUpload && <button type="button" className="btn btn-primary btn-small" onClick={() => setTarget({ kind: "new" })}>导入镜像</button>}>
        {actionError ? <Alert tone="danger" title="操作未完成">{personalImageErrorMessage(actionError)}</Alert> : null}
        {images.loading && !images.data ? <Skeleton lines={3} /> : null}
        {images.error ? <ErrorState error={images.error} onRetry={images.reload} /> : null}
        {images.data && items.length === 0 ? <EmptyState title="还没有个人镜像" hint={canUpload ? "导入后由管理员审核。" : undefined} /> : null}
        {items.map((item) => {
          const canCreate = personalImageCanCreate(item.status);
          const open = canUpload && item.status === "uploading";
          const known = ["uploading", "checking", "pending", "preparing", "ready", "failed", "rejected"].includes(item.status);
          const cancelable = known && item.visibility !== "public" && item.status !== "revoked" && Boolean(api.revokePersonalImage);
          const step = nextStep(item);
          return (
            <article className="node-card" key={item.id}>
              <header className="node-head">
                <div>
                  <h3>{item.name}</h3>
                  <p className="muted small">{poolLabel(item.pool)} · {sourceLabel(item.source)} · {visibilityLabel(item.visibility)}</p>
                </div>
                <Pill tone={personalImageStatusTone(item.status)}>{item.status === "uploading" ? "未传完" : personalImageStatusLabel(item.status)}</Pill>
              </header>
              {item.status === "uploading" ? (
                <p className="muted small">已上传 {formatBytes(item.offset)} / {formatBytes(item.size_bytes ?? item.offset)}</p>
              ) : null}
              {item.reason && ["failed", "rejected", "revoked"].includes(item.status) ? <p className="muted small">{item.reason}</p> : null}
              {step ? <p className="muted small">{step}</p> : null}
              <div className="form-actions">
                {open ? (
                  <>
                    <button type="button" className="btn btn-small btn-primary" onClick={() => setTarget({ kind: "resume", item })}>继续上传</button>
                    {cancelable ? <button type="button" className="btn btn-small btn-secondary" disabled={busyId === item.id} onClick={() => runAction(item, () => api.revokePersonalImage!(item.id, crypto.randomUUID(), item.status))}>取消</button> : null}
                  </>
                ) : null}
                {canUpload && item.status === "failed" && api.retryPersonalImage ? (
                  <button type="button" className="btn btn-small btn-primary" disabled={busyId === item.id} onClick={() => runAction(item, () => api.retryPersonalImage!(item.id, crypto.randomUUID()))}>重试</button>
                ) : null}
                {canCreate ? <Link className="btn btn-small btn-primary" to={`/workspaces/new?pool=${encodeURIComponent(item.pool)}&personal_image_id=${encodeURIComponent(item.id)}`}>创建工作区</Link> : null}
                {canUpload && (item.status === "rejected" || item.status === "revoked") ? (
                  <button type="button" className="btn btn-small btn-secondary" onClick={() => setTarget({ kind: "new" })}>重新导入</button>
                ) : null}
                {!open && item.status !== "rejected" && item.status !== "revoked" && cancelable && (item.status !== "failed" || api.revokePersonalImage) ? (
                  <button type="button" className="btn btn-small btn-ghost" disabled={Boolean(busyId)} onClick={() => setRevoke(item)}>{item.status === "ready" ? "撤销" : "取消"}</button>
                ) : null}
              </div>
            </article>
          );
        })}
      </Section>
      {confirmed && api.revokePersonalImage && <Modal title={confirmed.status === "ready" ? "撤销个人镜像" : "取消镜像处理"}
        onClose={() => setRevoke(null)} footer={<>
          <button className="btn btn-ghost" type="button" onClick={() => setRevoke(null)}>返回</button>
          <button className="btn btn-danger" type="button" disabled={Boolean(busyId)} onClick={() => {
            setRevoke(null);
            void runAction(confirmed, () => api.revokePersonalImage!(confirmed.id, crypto.randomUUID(), confirmed.status));
          }}>{confirmed.status === "ready" ? "确认撤销" : "确认取消"}</button>
        </>}>
        <p>撤销后将无法再用「{confirmed.name}」创建工作区。</p>
        {confirmed.status === "ready" && !canUpload && <p>当前未开放重新导入。</p>}
      </Modal>}
      {target && canUpload ? (
        <PersonalImageImportModal
          key={target.kind === "resume" ? target.item.id : "new"}
          capabilities={capabilities.data!}
          target={target}
          onClose={() => setTarget(null)}
          onChanged={() => images.reload()}
        />
      ) : null}
    </>
  );
}
