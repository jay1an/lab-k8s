vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return { ...actual, Link: ({ to, ...props }: { to: string } & Record<string, unknown>) => <a href={to} {...props} /> }
})
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PoolCard } from "../components/HomeCard";
import { cpuCreationBlocker } from "../lib/pool_access";
import onboarding from "../fixtures/me/me-onboarding.json";
import basic from "../fixtures/me/me-basic.json";
import type { Me, Pool } from "../api/types";

const cpuPool = { id: "cpu", open: true, requires_approval_for: [], max_lease_seconds: 3600 } as unknown as Pool;
const me = (homeStatus: string, configured = false, status = "active"): Me => ({ ...(onboarding as unknown as Me), subject: { ...(onboarding as any).subject, status }, home: { ...(onboarding as any).home, status: homeStatus, quota: { ...(onboarding as any).home.quota, configured } } }) as Me;

describe("首次创建 CPU 工作区条件", () => {
  it("未配置/配置中/失败/停用/池关闭都有具体原因", () => {
    expect(cpuCreationBlocker(me("NOT_CONFIGURED"), cpuPool)).toMatch(/个人盘尚未就绪/);
    expect(cpuCreationBlocker(me("PROVISIONING"), cpuPool)).toMatch(/正在配置/);
    expect(cpuCreationBlocker(me("FAILED"), cpuPool)).toMatch(/配置失败/);
    expect(cpuCreationBlocker(me("READY", true, "suspended"), cpuPool)).toMatch(/账号已停用/);
    expect(cpuCreationBlocker(me("READY", true), { ...cpuPool, open: false })).toMatch(/未开放/);
    expect(cpuCreationBlocker(me("READY", true), { ...cpuPool, requires_approval_for: ["basic"] })).toMatch(/仍需审批/);
  });
  it("就绪后允许，且等待后恢复会重新出现创建入口", () => {
    expect(cpuCreationBlocker(basic as unknown as Me, cpuPool)).toBeNull();
    const { rerender } = render(<PoolCard pool={cpuPool} tier="basic" onRequest={() => {}} cpuCreateHref="/templates" cpuBlocker="个人盘正在配置" />);
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("个人盘正在配置");
    rerender(<PoolCard pool={cpuPool} tier="basic" onRequest={() => {}} cpuCreateHref="/templates" cpuBlocker={null} />);
    expect(screen.getByRole("link", { name: "创建工作区" })).toHaveAttribute("href", "/templates");
  });
});
