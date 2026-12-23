import { formatDateTime } from "../lib/format";

export type WorkspaceExtraState = "active" | "expired" | "stopping" | "reclaiming" | "released" | string | null;

function count(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value) ? `${value} 张` : "待确认";
}

function stateLabel(state: WorkspaceExtraState): { label: string; tone: "info" | "warning" | "danger" | "success" | "neutral" } {
  switch (state) {
    case "active": return { label: "有效期内", tone: "success" };
    case "expired": return { label: "已到期", tone: "danger" };
    case "stopping":
    case "reclaiming": return { label: "停止中", tone: "warning" };
    case "released": return { label: "已释放", tone: "neutral" };
    default: return { label: "待确认", tone: "neutral" };
  }
}

export function WorkspaceGpuLease({
  baseCards,
  extraCards,
  extraValidUntil,
  extraState,
  coderHref,
  now = Date.now(),
}: {
  baseCards: number | null | undefined;
  extraCards: number | null | undefined;
  extraValidUntil: string | null | undefined;
  extraState: WorkspaceExtraState;
  coderHref?: string | null;
  now?: number;
}) {
  const borrowed = typeof extraCards === "number" && extraCards > 0;
  const showExtra = extraCards !== 0;
  const until = extraValidUntil ? Date.parse(extraValidUntil) : null;
  const untilMs = until === null || Number.isNaN(until) ? null : until;
  const released = extraState === "released";
  const reclaiming = extraState === "reclaiming" || extraState === "stopping";
  // 时间到期优先于 active 标签；只有有效且截止仍在未来才允许倒计时。
  const effectivelyExpired = extraState === "expired" || (untilMs !== null && untilMs <= now);
  const effectiveState = released ? "released" : reclaiming ? "reclaiming" : effectivelyExpired ? "expired" : extraState;
  const state = stateLabel(effectiveState);
  const minutes = untilMs === null ? null : Math.floor((untilMs - now) / 60000);
  const activeFuture = !released && !reclaiming && !effectivelyExpired && minutes !== null && minutes >= 0;
  const urgency = activeFuture && minutes <= 5 ? "5 分钟内" : activeFuture && minutes <= 30 ? "30 分钟内" : null;
  return (
    <div className="workspace-gpu-lease">
      <h4>GPU 额度（本次构建）</h4>
      <p className="muted small">
        基础 <strong>{count(baseCards)}</strong>
        {showExtra ? <> · 临时 <strong>{count(extraCards)}</strong></> : null}
        {borrowed ? (extraValidUntil ? ` · 临时额度到期 ${formatDateTime(extraValidUntil)}` : " · 到期时间待确认") : null}
        {showExtra ? <>{" · "}<span className={`pill pill-${state.tone}`}>临时额度：{state.label}</span></> : null}
      </p>
      {borrowed && !released ? (
        <div className={`alert alert-${effectivelyExpired || urgency === "5 分钟内" ? "danger" : "warning"}`}>
          {reclaiming ? (
            <><strong>临时额度到期，回收处理中。</strong> 工作区停止后，额度会自动更新。</>
          ) : effectivelyExpired ? (
            <><strong>临时额度已到期。</strong> 请先保存进度。继续使用前，请重新申请额度。</>
          ) : (
            <><strong>{urgency ? `临时额度将在${urgency}到期，请及时保存进度。` : "请及时保存进度。"}</strong> 自动回收会停止整个工作区，已保存的文件会保留。</>
          )}
          {coderHref ? <a className="btn btn-small btn-ghost" href={coderHref} target="_blank" rel="noopener noreferrer">打开 Coder</a> : null}
        </div>
      ) : null}
    </div>
  );
}
