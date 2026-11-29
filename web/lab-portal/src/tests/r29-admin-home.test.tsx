import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any, ssd: vi.fn() }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const base = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...base, subject: { ...base.subject, is_admin: true }, csrf_token: "qa", pools: [], grants: [] };
function userWith(home: Record<string, unknown>) {
  return { ...base, home: { ...base.home, ...home }, limits: { ...base.limits, home_bytes: 100 * 1024 ** 3 } };
}
function setup(user: ReturnType<typeof userWith>) {
  state.ssd = vi.fn();
  state.api = {
    getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    adminGetUser: vi.fn(async () => user), adminGetSSD: state.ssd,
    listGPUTypes: vi.fn(async () => ({ items: [] })),
  };
}
beforeEach(() => window.history.replaceState({}, "", "/lab/admin/users/" + base.subject.coder_user_id));
afterEach(cleanup);

describe("管理员个人磁盘统一状态", () => {
  it("READY 的历史 task id 不再显示正在进行，且不查询旧 SSD", async () => {
    setup(userWith({ status: "READY", provision_task_id: "old-task", quota: { configured: true, hard_limit_bytes: 100 * 1024 ** 3, used_bytes: null, enforce: "longhorn" }, disk_usage: { status: "fresh", total_bytes: 100 * 1024 ** 3, used_bytes: 1024 ** 2, available_bytes: 99 * 1024 ** 3, observed_at: "2026-11-29T00:00:00Z", source: "coder_agent" } }));
    render(<App />);
    expect(await screen.findByText("个人磁盘配置")).toBeInTheDocument();
    expect(screen.queryByText(/正在进行/)).not.toBeInTheDocument();
    expect(screen.getByText("历史配置任务")).toBeInTheDocument();
    expect(screen.queryByText("SSD 个人空间")).not.toBeInTheDocument();
    expect(screen.queryByText("开通/重试 SSD")).not.toBeInTheDocument();
    expect(state.ssd).not.toHaveBeenCalled();
    expect(screen.getByText(/用量采集于/)).toBeInTheDocument();
  });

  it("仅 PROVISIONING 显示处理中，FAILED 不假成功", async () => {
    setup(userWith({ status: "PROVISIONING", provision_task_id: "running-task", quota: { configured: false, hard_limit_bytes: null, used_bytes: null, enforce: "longhorn" } }));
    const { unmount } = render(<App />);
    expect(await screen.findByText("个人磁盘任务已提交，处理中")).toBeInTheDocument();
    unmount();
    setup(userWith({ status: "FAILED", provision_task_id: "failed-task", last_error: { code: "storage_failed", message: "backend failure" }, quota: { configured: false, hard_limit_bytes: null, used_bytes: null, enforce: "longhorn" } }));
    render(<App />);
    expect(await screen.findByText(/个人磁盘配置失败/)).toBeInTheDocument();
    expect(screen.queryByText("个人磁盘任务已提交，处理中")).not.toBeInTheDocument();
  });
});
