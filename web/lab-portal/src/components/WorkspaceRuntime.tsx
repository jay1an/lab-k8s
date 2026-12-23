import { formatBytes, formatDateTime } from "../lib/format";
import { Meter } from "./Meter";
import type { WorkspaceRuntimeUsage } from "../api/runtime";

function statusText(status: string): string {
  return status === "fresh" ? "实时" : status === "stale" ? "历史样本" : status === "none" ? "未分配" : "未知";
}
function pct(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value) ? `${Math.round(value)}%` : "未知";
}

export function WorkspaceRuntime({ runtime, error, loading, inactive, outdated }: { runtime: WorkspaceRuntimeUsage | null; error: unknown; loading: boolean; inactive?: boolean; outdated?: boolean }) {
  if (inactive) return <p className="muted small">工作区已停止或未运行。</p>;
  if (loading && !runtime) return <p className="muted small ws-sample">正在读取用量…</p>;
  if (!runtime || (runtime.status === 'unavailable' && !runtime.collected_at)) {
    return <p className="muted small ws-sample">{outdated ? "旧模板暂无实时用量采样。" : "暂无实时用量采样。"}</p>;
  }
  const refreshFailed = Boolean(error);
  const stale = refreshFailed || runtime.status === "stale" || runtime.cpu.status === "stale" || runtime.memory.status === "stale";
  const gpuStatus = runtime.gpus_status ?? (runtime.gpus.length === 0 ? "none" : runtime.gpus.some((gpu) => gpu.status === "unavailable") ? "unavailable" : "fresh");
  return (
    <div className="workspace-runtime">
      <h4>运行用量</h4>
      <p className="muted small">
        {refreshFailed ? "上次观测（刷新失败）" : stale ? "历史观测" : "实时观测"} {runtime.collected_at ? formatDateTime(runtime.collected_at) : "—"}
      </p>
      <div className="form-grid">
        <div>
          <Meter label={`CPU（${statusText(runtime.cpu.status)}）`} value={runtime.cpu.usage_vcpu} max={runtime.cpu.limit_vcpu} format={(v) => `${Number(v.toFixed(3))} vCPU`} unknown="未知" />
        </div>
        <div>
          <Meter label={`内存（${statusText(runtime.memory.status)}${(runtime.memory.usage_includes_cache ?? runtime.memory.includes_cache) ? "，含文件缓存" : ""}）`} value={runtime.memory.used_bytes} max={runtime.memory.limit_bytes} format={(v) => formatBytes(v)} unknown="未知" />
        </div>
      </div>
      <div>

        {gpuStatus === "unavailable" ? (
          <p className="muted small">GPU 用量暂不可用。</p>
        ) : runtime.gpus.length === 0 ? (
          <p className="muted small">未分配 GPU</p>
        ) : (
          <ul className="plain-list">
            {runtime.gpus.map((gpu, i) => (
              <li key={gpu.uuid} className="mono">
                {gpu.model || "GPU"} #{i + 1} ·
                显存 {gpu.memory_used_bytes != null ? formatBytes(gpu.memory_used_bytes) : "未知"} / {gpu.memory_total_bytes != null ? formatBytes(gpu.memory_total_bytes) : "未知"} · 利用率 {pct(gpu.utilization_percent)}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
