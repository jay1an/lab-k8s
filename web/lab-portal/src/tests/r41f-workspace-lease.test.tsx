import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WorkspaceGpuLease } from "../components/WorkspaceGpuLease";

describe("工作区本次构建 GPU 额度", () => {
  it("基础 1 张：显示基础额度，无借卡提示", () => {
    render(<WorkspaceGpuLease baseCards={1} extraCards={0} extraValidUntil={null} extraState="active" />);
    const text = document.querySelector('.workspace-gpu-lease p')!.textContent!;
    expect(text).toContain("基础 1 张");
    expect(text).not.toContain("临时");
    expect(text).not.toContain("到期");
    expect(screen.queryByText(/请及时保存进度/)).not.toBeInTheDocument();
  });
  it("临时 1 张：借卡提示和整工作区停止说明", () => {
    render(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil="2026-12-11T00:00:00Z" extraState="active" />);
    expect(document.querySelector('.workspace-gpu-lease p')!.textContent).toContain('基础 0 张 · 临时 1 张');
    expect(screen.getByText(/请及时保存进度/)).toBeInTheDocument();
    expect(screen.getByText(/停止整个工作区/)).toBeInTheDocument();
  });
  it("基础 1 + 临时 1：两项同时显示并提示保存", () => {
    render(<WorkspaceGpuLease baseCards={1} extraCards={1} extraValidUntil="2026-12-11T00:00:00Z" extraState="active" />);
    expect(document.querySelector('.workspace-gpu-lease p')!.textContent).toContain('基础 1 张 · 临时 1 张');
    expect(screen.getByText(/请及时保存进度/)).toBeInTheDocument();
  });
  it("确实借卡但缺日期时才显示到期时间待确认", () => {
    render(<WorkspaceGpuLease baseCards={1} extraCards={1} extraValidUntil={null} extraState="active" />);
    expect(screen.getByText(/到期时间待确认/)).toBeInTheDocument();
  });

  it("服务端状态区分到期、停止中、已释放、待确认", () => {
    const { rerender } = render(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil="2026-12-11T00:00:00Z" extraState="expired" />);
    expect(screen.getByText(/临时额度：已到期/)).toBeInTheDocument();
    rerender(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil="2026-12-11T00:00:00Z" extraState="stopping" />);
    expect(screen.getByText(/临时额度：停止中/)).toBeInTheDocument();
    rerender(<WorkspaceGpuLease baseCards={0} extraCards={1} extraValidUntil="2026-12-11T00:00:00Z" extraState="released" />);
    expect(screen.getByText(/临时额度：已释放/)).toBeInTheDocument();
    rerender(<WorkspaceGpuLease baseCards={undefined} extraCards={undefined} extraValidUntil={null} extraState={null} />);
    expect(document.querySelector('.workspace-gpu-lease p')!.textContent).toContain('基础 待确认 · 临时 待确认');
  });
});
