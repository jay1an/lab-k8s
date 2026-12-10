import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WorkspaceGpuLease } from "../components/WorkspaceGpuLease";

const NOW = Date.parse("2026-12-10T12:00:00Z");
const at = (minutes: number) => new Date(NOW + minutes * 60000).toISOString();
const panel = () => document.querySelector(".workspace-gpu-lease p")!.textContent!;

describe("工作区本次构建 GPU 额度", () => {
  it("基础 1 张、临时 0 张只显示已知基础额度", () => {
    render(<WorkspaceGpuLease baseCards={1} extraCards={0} extraValidUntil={null} extraState="active" now={NOW} />);
    expect(panel()).toContain("基础 1 张");
    expect(panel()).not.toContain("临时");
    expect(panel()).not.toContain("到期");
    expect(screen.queryByText(/请及时保存进度/)).not.toBeInTheDocument();
  });

  it("临时 1 张显示借卡保存和整工作区停止提示，缺日期才待确认", () => {
    render(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil={null} extraState="active" now={NOW} />);
    expect(panel()).toContain("临时 1 张");
    expect(panel()).toContain("到期时间待确认");
    expect(screen.getByText(/请及时保存进度/)).toBeInTheDocument();
    expect(screen.getByText(/停止整个工作区/)).toBeInTheDocument();
  });

  it("基础 1 + 临时 1 同时显示并以未来截止时间判断倒计时", () => {
    render(<WorkspaceGpuLease baseCards={1} extraCards={1} extraValidUntil={at(4)} extraState="active" now={NOW} />);
    expect(panel()).toContain("基础 1 张");
    expect(panel()).toContain("临时 1 张");
    expect(screen.getByText(/5 分钟内到期/)).toBeInTheDocument();
  });

  it("30 分钟提醒与超过 30 分钟不显示倒计时", () => {
    const { rerender } = render(<WorkspaceGpuLease baseCards={1} extraCards={1} extraValidUntil={at(20)} extraState="active" now={NOW} />);
    expect(screen.getByText(/30 分钟内到期/)).toBeInTheDocument();
    rerender(<WorkspaceGpuLease baseCards={1} extraCards={1} extraValidUntil={at(60)} extraState="active" now={NOW} />);
    expect(screen.queryByText(/分钟内到期/)).not.toBeInTheDocument();
    expect(screen.getByText(/请及时保存进度/)).toBeInTheDocument();
  });

  it("过期 1 小时、正好到期均显示已到期，不显示将在5分钟", () => {
    const { rerender } = render(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil={at(-60)} extraState="expired" now={NOW} />);
    expect(screen.getByText(/临时额度：已到期/)).toBeInTheDocument();
    expect(screen.queryByText(/将在5 分钟内/)).not.toBeInTheDocument();
    rerender(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil={at(0)} extraState="active" now={NOW} />);
    expect(screen.getByText(/临时额度：已到期/)).toBeInTheDocument();
    expect(screen.queryByText(/将在5 分钟内/)).not.toBeInTheDocument();
  });

  it("回收中沿用停止中，已释放不再显示保存/即将停止", () => {
    const { rerender } = render(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil={at(-5)} extraState="reclaiming" now={NOW} />);
    expect(screen.getByText(/临时额度：停止中/)).toBeInTheDocument();
    expect(screen.getByText(/回收处理中/)).toBeInTheDocument();
    expect(screen.queryByText(/请及时保存进度/)).not.toBeInTheDocument();
    rerender(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil={at(-60)} extraState="released" now={NOW} />);
    expect(screen.getByText(/临时额度：已释放/)).toBeInTheDocument();
    expect(screen.queryByText(/请及时保存进度/)).not.toBeInTheDocument();
    expect(screen.queryByText(/即将|分钟内/)).not.toBeInTheDocument();
  });

  it("缺少基础/临时数据时显示待确认", () => {
    render(<WorkspaceGpuLease baseCards={undefined} extraCards={undefined} extraValidUntil={null} extraState={null} now={NOW} />);
    expect(panel()).toContain("基础 待确认 · 临时 待确认");
    expect(screen.queryByText(/到期时间待确认/)).not.toBeInTheDocument();
  });
});
