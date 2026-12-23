import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HomeCard } from "../components/HomeCard";
import ready from "../fixtures/r21/home-longhorn-ready.json";
import type { Home } from "../api/types";

function home(extra: Record<string, unknown>): Home {
  return { ...(ready as unknown as Home), ...extra } as unknown as Home;
}
const nfs = { status: "fresh", kind: "nfs", nodes: [{ name: "lab-control-01", disk_path: "/data/lab-storage-platform" }], observed_at: "2026-11-29T10:00:00Z" };
const longhorn = { status: "fresh", kind: "longhorn", nodes: [{ name: "lab-t4-01", disk_path: "/data/longhorn" }, { name: "lab-t4-02", disk_path: "/data/longhorn" }], observed_at: "2026-11-29T10:00:00Z" };

describe("个人磁盘存储位置与采样", () => {
  it("旧 NFS 项目配额显示数据节点、来源与真实已用，不伪造可用", () => {
    render(<HomeCard home={home({ quota: { configured: true, hard_limit_bytes: 100 * 1024 ** 3, used_bytes: 123 * 1024 ** 2, enforce: "project_quota", usage_observed_at: "2026-11-29T10:00:00Z", usage_source: "project_quota", usage_status: "fresh" }, storage_location: nfs })} limitBytes={100 * 1024 ** 3} />);
    expect(screen.getByText(/NFS（旧版兼容存储）/)).toBeInTheDocument();
    expect(screen.getByText(/lab-control-01.*\/data\/lab-storage-platform/)).toBeInTheDocument();
    expect(screen.getByText(/内核项目配额/)).toBeInTheDocument();
    expect(screen.getByText(/123.*MiB/)).toBeInTheDocument();
    expect(screen.queryByText(/可用/)).not.toBeInTheDocument();
  });

  it("Longhorn 多副本列出实际节点和路径", () => {
    render(<HomeCard home={home({ storage_location: longhorn, quota: { configured: true, hard_limit_bytes: 100 * 1024 ** 3, used_bytes: 0, enforce: "longhorn", usage_observed_at: "2026-11-29T10:00:00Z", usage_status: "fresh", usage_source: "coder_agent" } })} limitBytes={100 * 1024 ** 3} />);
    expect(screen.getByText(/Longhorn（RWX 共享卷）/)).toBeInTheDocument();
    expect(screen.getByText(/lab-t4-01.*lab-t4-02/)).toBeInTheDocument();
    expect(screen.getByText("0 B")).toBeInTheDocument();
  });

  it("无用量/位置时明确未知而非 0，stale 标注非实时", () => {
    const { rerender } = render(<HomeCard home={home({ quota: { configured: true, hard_limit_bytes: 100 * 1024 ** 3, used_bytes: null, enforce: "unknown" }, storage_location: { status: "unavailable", kind: "nfs", nodes: [], observed_at: null } })} limitBytes={100 * 1024 ** 3} />);
    expect(screen.getByText(/暂时无法获取磁盘用量/)).toBeInTheDocument();
    expect(screen.getByText(/等待更新存储位置/)).toBeInTheDocument();
    expect(screen.queryByText("0 B")).not.toBeInTheDocument();
    rerender(<HomeCard home={home({ quota: { configured: true, hard_limit_bytes: 100 * 1024 ** 3, used_bytes: 5 * 1024 ** 2, enforce: "project_quota", usage_observed_at: "2026-11-29T09:00:00Z", usage_status: "stale", usage_source: "project_quota" }, storage_location: { ...nfs, status: "stale" } })} limitBytes={100 * 1024 ** 3} />);
    expect(screen.getByText(/上次用量采样/)).toBeInTheDocument();
    expect(screen.getByText(/非实时/)).toBeInTheDocument();
    expect(screen.getByText(/可能已变化/)).toBeInTheDocument();
  });
});
