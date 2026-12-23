import { formatDateTime } from "../lib/format";
import { Archive, CloudUpload } from "lucide-react";
import { useEffect, useState } from "react";
import { Alert, ErrorState, Skeleton } from "../components/ui";
import { useAsync } from "../hooks/useAsync";
import { usePortal } from "../portal/PortalProvider";
import { ApiError } from "../api/client";
import type { HomeBackupFrequency } from "../api/home-backup";

const FREQ: Array<{ value: HomeBackupFrequency; label: string }> = [
  { value: "manual", label: "仅手动" }, { value: "hourly", label: "每小时" },
  { value: "daily", label: "每天" }, { value: "weekly", label: "每周" },
];
function scheduledLabel(state: string): string {
  switch (state) {
    case "success": return "成功";
    case "failed": return "失败";
    case "no_new_data": return "无新数据";
    default: return "未知";
  }
}

const STATE_LABEL: Record<string, string> = { PENDING: "排队中", LEASED: "执行中", RUNNING: "备份中", READY: "已完成", FAILED: "失败" };
function stateLabel(status: string): string { return STATE_LABEL[status] ?? status; }
function localTime(value?: string | null): string {
  return value ? formatDateTime(value) : "—";
}

export function BackupSection() {
  const { api, me } = usePortal();
  const supported = Boolean(api.getMyHomeBackupSettings);
  const settings = useAsync(() => supported ? api.getMyHomeBackupSettings!() : Promise.reject(new Error("unsupported")), [api, supported]);
  const status = useAsync(() => supported ? api.getMyHomeBackupStatus!() : Promise.resolve({ items: [], active: null, latest: null }), [api, supported]);

  const [frequency, setFrequency] = useState<HomeBackupFrequency>("daily");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState("");
  const [autoStopped, setAutoStopped] = useState(false);

  useEffect(() => {
    if (!dirty && settings.data && typeof settings.data.enabled === "boolean") {
      setFrequency(settings.data.enabled ? settings.data.frequency : "manual");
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
      setMessage("已提交备份任务。"); settings.reload(); status.reload();
    } catch (reason) { setError(reason); } finally { setBusy(false); }
  };

  const active = status.data ? status.data.active : settings.data?.active;
  const latest = status.data?.latest ?? settings.data?.latest ?? null;
  const shown = active ?? latest;
  const effectiveEnabled = frequency !== "manual";
  const running = Boolean(active && ["PENDING", "LEASED", "RUNNING"].includes(active.status));
  const targetUnavailable = settings.data ? settings.data.target_configured === false || settings.data.target_state === "UNAVAILABLE" : false;
  const disabledReason = status.error || settings.error ? "无法确认备份状态" : targetUnavailable ? "个人磁盘备份目标未配置" : !homeReady ? "个人盘尚未就绪" : unavailable || !supported ? "个人磁盘备份服务未配置或暂不可用" : running ? "已有备份任务进行中" : null;


  const data = settings.data;
  const scheduled = data?.scheduled;
  const confirmed = data?.last_confirmed_success_at;
  const hasConfirmedField = data && Object.prototype.hasOwnProperty.call(data, "last_confirmed_success_at");
  const daily = scheduled?.platform_daily === true;
  const dailyLate = daily && (!scheduled.last_success_at || Date.now() - Date.parse(scheduled.last_success_at) > 30 * 3600000);
  const mode = data?.enabled ? data.frequency : "manual";
  const refresh = () => { status.reload(); settings.reload(); };

  if (!supported || unavailable) return <Alert tone="info" title="个人磁盘备份暂不可用" />;
  if (!data && settings.loading) return <Skeleton lines={3} />;
  if (!data || settings.error) return <ErrorState error={settings.error} onRetry={refresh} />;
  return (
    <section className="desk-panel disk-backup">
      <header>
        <h2><Archive />个人盘备份</h2>
        <button type="button" className="btn btn-small btn-secondary"
          disabled={busy || Boolean(disabledReason) || !status.data || !api.requestMyHomeBackup}
          title={disabledReason ?? undefined} onClick={backupNow}><CloudUpload />立即备份</button>
      </header>
      <div className="disk-last">
        <span>{daily ? "平台每日备份" : mode !== "manual" ? "自动备份 · " + FREQ.find(f => f.value === mode)?.label : "个人备份"} · NAS</span>
        {hasConfirmedField
          ? <strong>{confirmed ? "上次成功 " + localTime(confirmed) : "尚无已确认成功"}</strong>
          : <span>旧接口未提供整体上次确认成功时间</span>}
        {shown && <span>{active ? stateLabel(active.status) + (active.trigger === "scheduled" ? " · 自动" : " · 手动") : "最近：" + stateLabel(shown.status)}</span>}
      </div>
      {targetUnavailable && <Alert tone="warning" title="备份目标未配置" />}
      {!homeReady && <p className="backup-note">个人盘尚未就绪</p>}
      {status.error ? <ErrorState compact error={status.error} onRetry={refresh} /> : null}
      {error ? <ErrorState error={error} compact /> : null}
      {message && <p className="backup-note" role="status">{message}</p>}
      {autoStopped && running && <button type="button" className="btn btn-small btn-ghost" onClick={refresh}>刷新任务状态</button>}
      {shown?.status === "FAILED" && <p className="backup-note">备份失败，可重新提交。</p>}
      {scheduled?.state === "failed" ? <Alert tone="danger" title="定时备份失败">可手动重试。已有的备份会保留。</Alert>
        : dailyLate && <Alert tone="warning" title="最近 30 小时未确认日备成功" />}
      <details>
        <summary>备份记录</summary>
        <dl>
          <div><dt>手动备份</dt><dd>{data.last_success_at ? localTime(data.last_success_at) : "尚未成功备份"}</dd></div>
          {shown?.created_at && <div><dt>任务提交</dt><dd>{localTime(shown.created_at)}</dd></div>}
          {shown?.source_snapshot_at && <div><dt>快照时刻</dt><dd>{localTime(shown.source_snapshot_at)}</dd></div>}
        </dl>
        <div className="backup-scheduled">
          <h4>定时备份结果</h4>
          {!Object.prototype.hasOwnProperty.call(data, "scheduled") ? <p>尚未提供定时备份结果（旧接口）</p> :
            !scheduled ? <p>尚未收到定时备份结果</p> : <>
              <p>最近一次：{scheduledLabel(scheduled.state)}
                {scheduled.observed_at ? " · 检查于 " + localTime(scheduled.observed_at) : ""}</p>
              <p>定时上次确认成功 {scheduled.last_success_at ? localTime(scheduled.last_success_at) : "尚无"}</p>
              {scheduled.state === "no_new_data" && <p>本次没有新数据，上次成功时间不变。</p>}
              {scheduled.state === "unknown" && <p>状态未知，不表示成功。</p>}
              {!daily && mode === "manual" && <p>自动备份当前关闭，历史备份仍然保留。</p>}
            </>}
        </div>
      </details>
      {api.updateMyHomeBackupSettings && <details>
        <summary>{daily ? "额外备份设置" : "自动备份设置"}</summary>
        <div className="backup-extra">
          <select aria-label="备份频率" value={frequency} disabled={busy} onChange={(e) => {
            setFrequency(e.target.value as HomeBackupFrequency);
            setDirty(e.target.value !== mode);
            setMessage("");
          }}>
            {FREQ.map(f => <option key={f.value} value={f.value}>{f.value === "manual" && daily ? "不额外备份" : f.label}</option>)}
          </select>
          <button type="button" className="btn btn-primary" disabled={busy || !dirty || (targetUnavailable && effectiveEnabled)}
            onClick={save}>保存备份设置</button>
        </div>
        {daily && <p>此设置不影响平台每日备份。</p>}
      </details>}
    </section>
  );
}
