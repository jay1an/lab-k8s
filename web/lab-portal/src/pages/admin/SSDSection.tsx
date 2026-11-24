import { useEffect, useState } from "react";
import { Alert, ErrorState, Field, Section, Skeleton } from "../../components/ui";
import { useAsync } from "../../hooks/useAsync";
import { usePortal } from "../../portal/PortalProvider";
import type { AdminUser } from "../../api/types";
import type { SSDSpaceStatus } from "../../api/ssd";
import { formatBytes } from "../../lib/format";

const LABEL: Record<SSDSpaceStatus, string> = { NOT_CONFIGURED: "尚未配置", PENDING: "待配置", PROVISIONING: "开通中", READY: "可用", FAILED: "故障", SUSPENDED: "已暂停", UNAVAILABLE: "不可用" };

export function SSDSection({ user }: { user: AdminUser }) {
  const { api } = usePortal();
  const supported = Boolean(api.adminGetSSD);
  const state = useAsync(() => supported ? api.adminGetSSD!(user.subject.coder_user_id) : Promise.resolve(null), [api, user.subject.coder_user_id, supported], user.subject.coder_user_id);
  const [gib, setGib] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [dirty, setDirty] = useState(false);
  const [autoStopped, setAutoStopped] = useState(false);

  useEffect(() => {
    setDirty(false);
    setGib('');
    setReason('');
    setError(null);
    setAutoStopped(false);
  }, [user.subject.coder_user_id]);

  useEffect(() => {
    if (!dirty && state.data?.desired_bytes != null) setGib(String(Math.round((state.data.desired_bytes / 1024 ** 3) * 1000) / 1000));
  }, [state.data?.desired_bytes, dirty]);
  useEffect(() => {
    const status = state.data?.status;
    if (status !== "PENDING" && status !== "PROVISIONING") return;
    let ticks = 0;
    setAutoStopped(false);
    const timer = setInterval(() => { ticks += 1; if (ticks > 120) { clearInterval(timer); setAutoStopped(true); } else state.reload(); }, 5000);
    return () => clearInterval(timer);
  }, [state.data?.status, state.reload]);

  const save = async (provision: boolean) => {
    const bytes = Math.round(Number(gib) * 1024 ** 3);
    if (!Number.isFinite(bytes) || bytes <= 0) { setError(new Error("SSD 目标容量需为正数 GiB。")); return; }
    setBusy(true); setError(null);
    try {
      if (provision) await api.adminProvisionSSD!(user.subject.coder_user_id, crypto.randomUUID());
      else await api.adminSetSSDDesired!(user.subject.coder_user_id, bytes, reason.trim(), crypto.randomUUID());
      setDirty(false);
      state.reload();
    } catch (failure) { setError(failure); } finally { setBusy(false); }
  };

  if (!supported) return null

  return (
    <Section title="SSD 个人空间" description="与 Home 独立；所有工作区共享同一份 SSD。目标保存后需等待实际生效。">
      {state.loading ? <Skeleton lines={3} /> : null}
      {autoStopped ? (
        <Alert tone="info" title="自动刷新已暂停">
          配置仍在后台处理；可手动刷新查看最新状态。
          <button type="button" className="btn btn-small btn-ghost" onClick={() => { setAutoStopped(false); state.reload(); }}>手动刷新</button>
        </Alert>
      ) : null}
      {state.error ? <ErrorState error={state.error} onRetry={state.reload} /> : null}
      {!state.data ? (
        <>
          <Alert tone="info" title="SSD 尚未配置">可以直接设置目标容量并开通；已有文件不会被前端删除。</Alert>
          <div className="form-grid">
            <Field label="SSD 目标容量（GiB）"><input type="number" min={1} step={0.001} value={gib} onChange={(e) => { setDirty(true); setGib(e.target.value); }} /></Field>
            <Field label="变更原因"><input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} /></Field>
          </div>
          {error ? <p className="field-error" role="alert">{error instanceof Error ? error.message : "操作失败"}</p> : null}
          <div className="form-actions">
            <button type="button" className="btn btn-primary" disabled={busy || !gib || !reason.trim()} onClick={() => save(false)}>保存目标</button>
            <button type="button" className="btn btn-secondary" disabled={busy || !gib} onClick={() => save(true)}>开通 SSD</button>
          </div>
        </>
      ) : null}
      {state.data ? (
        <>
          <dl className="definitions definitions-wide">
            <div className="definition"><dt>状态</dt><dd>{LABEL[state.data.status]}</dd></div>
            <div className="definition"><dt>目标容量</dt><dd>{formatBytes(state.data.desired_bytes)}</dd></div>
            <div className="definition"><dt>实际生效</dt><dd>{formatBytes(state.data.effective_bytes)}</dd></div>
            <div className="definition"><dt>已用</dt><dd>{formatBytes(state.data.used_bytes)}</dd></div>
            <div className="definition"><dt>剩余</dt><dd>{formatBytes(state.data.free_bytes)}</dd></div>
            <div className="definition"><dt>来源节点</dt><dd>{state.data.source_node || "未知"}</dd></div>
          </dl>
          {state.data.last_error ? <Alert tone="danger" title={`SSD 故障：${state.data.last_error.code}`}>{state.data.last_error.message}</Alert> : null}
          <div className="form-grid">
            <Field label="SSD 目标容量（GiB）"><input type="number" min={1} step={0.001} value={gib} onChange={(e) => { setDirty(true); setGib(e.target.value); }} /></Field>
            <Field label="变更原因"><input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} /></Field>
          </div>
          {error ? <p className="field-error" role="alert">{error instanceof Error ? error.message : "操作失败"}</p> : null}
          <div className="form-actions">
            <button type="button" className="btn btn-primary" disabled={busy || !gib || !reason.trim()} onClick={() => save(false)}>保存目标</button>
            <button type="button" className="btn btn-secondary" disabled={busy || state.data.status === "READY" || state.data.status === "PROVISIONING"} onClick={() => save(true)}>开通/重试 SSD</button>
            <span className="muted small">缩容被后端拒绝时保留原值和文件，不做前端假成功；未知容量显示未知。</span>
          </div>
        </>
      ) : null}
    </Section>
  );
}
