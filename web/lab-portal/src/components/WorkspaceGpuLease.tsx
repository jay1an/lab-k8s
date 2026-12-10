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
  const state = stateLabel(extraState);
  const borrowed = typeof extraCards === "number" && extraCards > 0;
  const showExtra = extraCards !== 0;
  const until = extraValidUntil ? Date.parse(extraValidUntil) : null;
  const minutes = until === null || Number.isNaN(until) ? null : Math.floor((until - now) / 60000);
  const urgency = minutes !== null && minutes <= 5 ? "5 分钟内" : minutes !== null && minutes <= 30 ? "30 分钟内" : null;
  return (
    <div className="workspace-gpu-lease">
      <h4>GPU 额度（本次构建）</h4>
      <p className="muted small">
        基础 <strong>{count(baseCards)}</strong>
        {showExtra ? <> · 临时 <strong>{count(extraCards)}</strong></> : null}
        {borrowed ? (extraValidUntil ? ` · 临时额度到期 ${formatDateTime(extraValidUntil)}` : " · 到期时间待确认") : null}
        {showExtra ? <>{" · "}<span className={`pill pill-${state.tone}`}>临时额度：{state.label}</span></> : null}
      </p>
      {borrowed ? (
        <div className={`alert alert-${extraState === "expired" || urgency === "5 分钟内" ? "danger" : "warning"}`}>
          <strong>{urgency ? `临时额度将在${urgency}到期，请及时保存进度。` : "请及时保存进度。"}</strong> 启用自动回收后，临时额度到期会停止整个工作区（同一 Pod 的所有 GPU 一起停止）；工作区定义和个人盘保留。
          {coderHref ? <a className="btn btn-small btn-ghost" href={coderHref} target="_blank" rel="noopener noreferrer">打开 Coder 保存/更新</a> : null}
        </div>
      ) : null}
    </div>
  );
}
