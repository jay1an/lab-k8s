import { useEffect, useState } from "react";
import { Alert, ErrorState, Section, Skeleton } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { usePortal } from "../portal/PortalProvider";
import { ApiError } from "../api/client";
import type { HomeBackupFrequency } from "../api/home-backup";

const FREQ: Array<{ value: HomeBackupFrequency; label: string }> = [
  { value: "manual", label: "仅手动" }, { value: "hourly", label: "每小时" },
  { value: "daily", label: "每天" }, { value: "weekly", label: "每周" },
];
const STATE_LABEL: Record<string, string> = { PENDING: "排队中", LEASED: "执行中", RUNNING: "备份中", READY: "已完成", FAILED: "失败" };
function stateLabel(status: string): string { return STATE_LABEL[status] ?? status; }
function localTime(value?: string | null): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("zh-CN", { timeZoneName: "short" });
}

export function BackupSection() {
  const { api, me } = usePortal();
  const supported = Boolean(api.getMyHomeBackupSettings);
  const settings = useAsync(() => supported ? api.getMyHomeBackupSettings!() : Promise.reject(new Error("unsupported")), [api, supported]);
  const status = useAsync(() => supported ? api.getMyHomeBackupStatus!() : Promise.resolve({ items: [], active: null, latest: null }), [api, supported]);
  const [enabled, setEnabled] = useState(true);
  const [frequency, setFrequency] = useState<HomeBackupFrequency>("daily");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState("");
  const [autoStopped, setAutoStopped] = useState(false);

  useEffect(() => {
    if (!dirty && settings.data && typeof settings.data.enabled === "boolean") {
      setEnabled(settings.data.enabled);
      setFrequency(settings.data.frequency);
    }
  }, [settings.data, dirty]);
  useEffect(() => {
    const active = status.data?.active;
    if (!active || !["PENDING", "LEASED", "RUNNING"].includes(active.status)) return;
    let ticks = 0;
    setAutoStopped(false);
    const timer = setInterval(() => {
      ticks += 1;
      if (ticks > 120) { clearInterval(timer); setAutoStopped(true); return; }
      status.reload(); settings.reload();
    }, 5000);
    return () => clearInterval(timer);
  }, [status.data?.active?.status, status.reload, settings.reload]);

  const unavailable = settings.error instanceof ApiError && (settings.error.status === 404 || settings.error.status === 501);
  const homeReady = me?.home.status === "READY";
  const backendKind = (me?.home.backend as { kind?: string } | undefined)?.kind;
  const backupMode = backendKind === "longhorn" ? "Longhorn 整卷快照/增量备份" : backendKind === "nfs" ? "旧 NFS 文件备份" : "服务端按当前后端模式备份";
  const save = async () => {
    setBusy(true); setError(null); setMessage("");
    try {
      await api.updateMyHomeBackupSettings!({ enabled: effectiveEnabled, frequency }, crypto.randomUUID());
      setDirty(false); setMessage("备份设置已保存。"); settings.reload(); status.reload();
    } catch (reason) { setError(reason); } finally { setBusy(false); }
  };
  const backupNow = async () => {
    setBusy(true); setError(null); setMessage("");
    try {
      await api.requestMyHomeBackup!(crypto.randomUUID());
      setMessage("备份任务已提交；排队或开始不会更新上次成功时间。"); settings.reload(); status.reload();
    } catch (reason) { setError(reason); } finally { setBusy(false); }
  };

  const active = status.data?.active;
  const latest = status.data?.latest ?? settings.data?.latest ?? null;
  const shown = active ?? latest;
  const effectiveEnabled = frequency === "manual" ? false : enabled;
  const running = Boolean(active && ["PENDING", "LEASED", "RUNNING"].includes(active.status));
  const targetUnavailable = settings.data ? settings.data.target_configured === false || settings.data.target_state === "UNAVAILABLE" : false;
  const disabledReason = targetUnavailable ? "个人磁盘备份目标未配置" : !homeReady ? "Home 尚未就绪" : unavailable || !supported ? "个人磁盘备份服务未配置或暂不可用" : running ? "已有备份任务进行中" : null;

  return (
    <Section title="个人磁盘备份到 NAS" description={`${backupMode}；不需要填写地址或凭据。立即备份与自动备份共用同一任务，重复提交只保留一个活动任务。`}>
      {!supported || unavailable ? <Alert tone="info" title="个人磁盘备份暂不可用">后端尚未提供个人磁盘备份接口；本页不会用旧 SSD 同步冒充。</Alert> : null}
      {targetUnavailable ? <Alert tone="warning" title="备份目标未配置">服务端尚未配置受控备份目标；立即备份不可用，也不会伪造成功时间。</Alert> : null}
      {settings.loading ? <Skeleton lines={3} /> : null}
      {settings.error && !unavailable && !(settings.error instanceof Error && settings.error.message === "unsupported") ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
      {supported && !unavailable && settings.data ? (
        <>
          <div className="form-grid">
            <label className="field"><span className="field-label">自动备份</span><input type="checkbox" checked={effectiveEnabled} disabled={frequency === "manual"} onChange={(e) => { setDirty(true); setEnabled(e.target.checked); }} /></label>
            <label className="field"><span className="field-label">允许频率</span>
              <select value={frequency} onChange={(e) => { setDirty(true); setFrequency(e.target.value as HomeBackupFrequency); }}>
                {FREQ.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
              </select>
            </label>
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn-primary" disabled={busy || !dirty} onClick={save}>{busy ? "保存中…" : "保存备份设置"}</button>
            <button type="button" className="btn btn-secondary" disabled={busy || Boolean(disabledReason)} title={disabledReason ?? undefined} onClick={backupNow}>立即备份</button>
          </div>
          {message ? <Alert tone="success" title={message} /> : null}
          {autoStopped ? <Alert tone="info" title="自动刷新已暂停">备份仍可能在后台运行；可手动刷新查看最新状态。<button type="button" className="btn btn-small btn-ghost" onClick={() => { setAutoStopped(false); status.reload(); settings.reload(); }}>手动刷新</button></Alert> : null}
          {error ? <ErrorState error={error} compact /> : null}
          <dl className="definitions definitions-wide">
            <div className="definition"><dt>上次成功</dt><dd>{settings.data.last_success_at ? localTime(settings.data.last_success_at) : "尚未成功备份"}</dd></div>
            <div className="definition"><dt>当前状态</dt><dd>{active ? `${stateLabel(active.status)}（${active.trigger === "scheduled" ? "自动" : "手动"}${active.consistency_mode === "snapshot" ? " · 快照模式" : active.consistency_mode === "live_file_copy" ? " · 运行中文件复制" : ""}）` : latest ? `最近：${stateLabel(latest.status)}` : "无活动任务"}</dd></div>
            <div className="definition"><dt>提交时间</dt><dd>{localTime(shown?.created_at)}</dd></div>
            <div className="definition"><dt>快照时刻</dt><dd>{localTime(shown?.source_snapshot_at)}</dd></div>
          </dl>
          {active?.status === "FAILED" || (!active && latest?.status === "FAILED") ? (
            <Alert tone="danger" title="备份失败">上次成功时间保持不变，已有备份不会被删除，可重试。</Alert>
          ) : null}
          <p className="quota-footnote">开始/排队不会更新上次成功时间；只有服务端确认备份完成后才更新。快照模式按 Longhorn 快照时刻；自动周期触发尚未验收，不承诺已成功。关闭自动备份不会删除历史备份。</p>
        </>
      ) : null}
    </Section>
  );
}
