import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HomeCard } from "../components/HomeCard";
import { WorkspaceRuntime } from "../components/WorkspaceRuntime";
import ready from "../fixtures/r21/home-longhorn-ready.json";
import type { Home } from "../api/types";
import type { WorkspaceRuntimeUsage } from "../api/runtime";

const GIB = 1024 ** 3;
function diskHome(status: "fresh" | "stale", total: number, used: number, available: number): Home {
  // The wire format is an integer number of bytes, even for 1.9 GiB.
  const home = ready as unknown as Home;
  return {
    ...home,
    quota: { ...home.quota, configured: true, hard_limit_bytes: 100 * GIB, used_bytes: Math.floor(used), enforce: "longhorn" },
    disk_usage: {
      status, total_bytes: Math.round(total), used_bytes: Math.floor(used), available_bytes: Math.floor(available),
      observed_at: "2026-12-01T10:00:00Z", source: "coder_agent",
    },
  };
}
const runtime: WorkspaceRuntimeUsage = { workspace_id: "w1", collected_at: "2026-12-01T10:00:00Z", cpu: { status: "fresh", limit_vcpu: 8, usage_vcpu: 0.008, usage_percent_of_limit: 0.1 }, memory: { status: "fresh", limit_bytes: 16 * GIB, used_bytes: 233 * 1024 ** 2, includes_cache: true }, gpus_status: "none", gpus: [] };

describe("R31 历史磁盘与工作区运行卡", () => {
  it("扩容前旧样本整组标历史，不把旧可用当当前容量", () => {
    const { rerender } = render(<HomeCard home={diskHome("stale", 1.9 * GIB, 1.8 * GIB, 0.1 * GIB)} limitBytes={100 * GIB} />);
    expect(screen.getByText(/历史 1\.8 GiB/)).toBeInTheDocument();
    expect(screen.getByText(/历史样本：总量 1\.9 GiB/)).toBeInTheDocument();
    expect(screen.getByText(/当前可用等待新采样/)).toBeInTheDocument();
    expect(screen.queryByLabelText("个人磁盘已用")).not.toBeInTheDocument();
    rerender(<HomeCard home={diskHome("fresh", 98.4 * GIB, 0.1 * GIB, 98.3 * GIB)} limitBytes={100 * GIB} />);
    expect(screen.getByLabelText("个人磁盘已用")).toBeInTheDocument();
    expect(screen.queryByText(/历史样本/)).not.toBeInTheDocument();
  });

  it("工作区 CPU/内存与 0 GPU 显示，GPU 采集异常不写 0", () => {
    const { rerender } = render(<WorkspaceRuntime runtime={runtime} error={null} loading={false} />);
    expect(screen.getAllByText(/8.*vCPU/).length).toBeGreaterThan(0);
    expect(screen.getByText(/含文件缓存/)).toBeInTheDocument();
    expect(screen.getByText(/未分配 GPU/)).toBeInTheDocument();
    rerender(<WorkspaceRuntime runtime={{ ...runtime, gpus_status: "unavailable", gpus: [] }} error={null} loading={false} />);
    expect(screen.getByText(/GPU 用量暂不可用/)).toBeInTheDocument();
  });

  it("HTTP 200 unavailable/null 显示暂无实时采样；请求失败/历史/部分缺失分别处理", () => {
    const unavailable = { ...runtime, status: "unavailable" as const, collected_at: null, cpu: { ...runtime.cpu, status: "unavailable" as const, usage_vcpu: null, usage_percent_of_limit: null }, memory: { ...runtime.memory, status: "unavailable" as const, used_bytes: null } };
    const { rerender } = render(<WorkspaceRuntime runtime={unavailable} error={null} loading={false} />);
    expect(screen.getByText(/暂无实时用量采样/)).toBeInTheDocument();
    rerender(<WorkspaceRuntime runtime={null} error={new Error("http 500")} loading={false} />);
    expect(screen.getByText(/暂无实时用量采样/)).toBeInTheDocument();
    rerender(<WorkspaceRuntime runtime={{ ...runtime, cpu: { ...runtime.cpu, status: "stale" } }} error={null} loading={false} />);
    expect(screen.getByText(/历史观测/)).toBeInTheDocument();
    rerender(<WorkspaceRuntime runtime={{ ...runtime, cpu: { ...runtime.cpu, status: "unavailable", usage_vcpu: null, usage_percent_of_limit: null } }} error={null} loading={false} />);
    expect(screen.getByText(/CPU（未知）/)).toBeInTheDocument();
    expect(screen.getByText(/内存（实时/)).toBeInTheDocument();
  });

  it("旧模板采样不可用与最新模板缺样提示分开，不把缺值显示为 0", () => {
    const { rerender } = render(<WorkspaceRuntime runtime={null} error={new Error("unavailable")} loading={false} outdated />);
    expect(screen.getByText(/旧模板暂无实时用量采样/)).toBeInTheDocument();
    rerender(<WorkspaceRuntime runtime={null} error={new Error("unavailable")} loading={false} />);
    expect(screen.getByText(/暂无实时用量采样/)).toBeInTheDocument();
    expect(screen.queryByText(/0 vCPU/)).not.toBeInTheDocument();
  });

  it("停止的工作区不显示实时用量", () => {
    render(<WorkspaceRuntime runtime={runtime} error={null} loading={false} inactive />);
    expect(screen.getByText(/已停止或未运行/)).toBeInTheDocument();
    expect(screen.queryByText(/实时观测/)).not.toBeInTheDocument();
  });
});
