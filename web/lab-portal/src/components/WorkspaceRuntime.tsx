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
  if (inactive) return <p className="muted small">工作区已停止或未运行，不显示实时用量；历史上次样本以服务端观测为准。</p>;
  if (loading && !runtime) return <p className="muted small">正在读取本工作区运行用量…</p>;
  if (error && !runtime) return <p className="muted small">{outdated ? "当前构建使用旧模板，未返回 workspace_runtime_v1 实时采样；规格仍来自可信构建，请保存进度后自行择时更新。" : "暂无实时用量采样；不会用节点数据冒充工作区用量，也不显示为 0。"}</p>;
  if (!runtime) return <p className="muted small">运行用量暂未接入。</p>;
  if (runtime.status === 'unavailable' && !runtime.collected_at) return <p className="muted small">{outdated ? "当前构建使用旧模板，暂无实时用量采样；可信配置仍保留，请保存进度后自行择时更新。" : "暂无实时用量采样；不会用节点数据冒充工作区用量，也不显示为 0。"}</p>;
  const refreshFailed = Boolean(error);
  const stale = refreshFailed || runtime.status === "stale" || runtime.cpu.status === "stale" || runtime.memory.status === "stale";
  const gpuStatus = runtime.gpus_status ?? (runtime.gpus.length === 0 ? "none" : runtime.gpus.some((gpu) => gpu.status === "unavailable") ? "unavailable" : "fresh");
  return (
    <div className="workspace-runtime">
      <h4>运行用量</h4>
      <p className="muted small">
        {refreshFailed ? "上次观测（刷新失败）" : stale ? "历史观测" : "实时观测"} {runtime.collected_at ? formatDateTime(runtime.collected_at) : "—"}
        {runtime.pod_name ? ` · Pod ${runtime.pod_name}` : ""}
        {" · 时间来自服务端当前工作区观测，不是节点遥测"}
      </p>
      <div className="form-grid">
        <div>
          <p className="muted small">CPU（{statusText(runtime.cpu.status)}）</p>
          <p className="mono">
            {runtime.cpu.usage_vcpu ?? "未知"} / {runtime.cpu.limit_vcpu ?? "未知"} vCPU · {pct(runtime.cpu.usage_percent_of_limit)}
          </p>
          <Meter label="CPU 运行用量" value={runtime.cpu.usage_vcpu} max={runtime.cpu.limit_vcpu} format={(v) => `${v.toFixed(2)} vCPU`} unknown="未知" />
        </div>
        <div>
          <p className="muted small">内存（{statusText(runtime.memory.status)}{(runtime.memory.usage_includes_cache ?? runtime.memory.includes_cache) ? "，含文件缓存" : ""}）</p>
          <p className="mono">
            {runtime.memory.used_bytes != null ? formatBytes(runtime.memory.used_bytes) : "未知"} / {runtime.memory.limit_bytes != null ? formatBytes(runtime.memory.limit_bytes) : "未知"}
          </p>
          <Meter label="内存运行用量" value={runtime.memory.used_bytes} max={runtime.memory.limit_bytes} format={(v) => formatBytes(v)} unknown="未知" />
        </div>
      </div>
      <div>
        <p className="muted small">GPU（{statusText(gpuStatus)}）</p>
        {gpuStatus === "unavailable" ? (
          <p className="muted small">GPU 采集不可用，未知；不代表 0。</p>
        ) : runtime.gpus.length === 0 ? (
          <p className="muted small">未分配 GPU（当前配置与可见性已核对）。</p>
        ) : (
          <ul className="plain-list">
            {runtime.gpus.map((gpu) => (
              <li key={gpu.uuid} className="mono">
                {gpu.model ?? "型号未知"} · {gpu.uuid} · 
                显存 {gpu.memory_used_bytes != null ? formatBytes(gpu.memory_used_bytes) : "未知"} / {gpu.memory_total_bytes != null ? formatBytes(gpu.memory_total_bytes) : "未知"} · 利用率 {pct(gpu.utilization_percent)}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
