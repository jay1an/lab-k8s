import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";
import { ApiError } from "../api";

const state = vi.hoisted(() => ({ api: null as any, ssdCalls: [] as string[] }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const admin = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa", pools: [], grants: [], home: { ...admin.home, status: "READY", quota: { ...admin.home.quota, configured: true, hard_limit_bytes: 10 * 1024 ** 3, used_bytes: null } } };
const settings = { enabled: true, frequency: "daily", last_attempt_at: null, last_success_at: null, target_configured: true, target_state: "READY" };
const pending = { backup_id: "b1", status: "PENDING", trigger: "manual", created_at: "2026-11-24T00:00:00Z" };
const failed = { backup_id: "b2", status: "FAILED", trigger: "manual", created_at: "2026-11-24T01:00:00Z", error_message: "backup failed" };

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/storage");
  state.ssdCalls = [];
  state.api = {
    getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    getMyHomeBackupSettings: vi.fn(async () => settings),
    getMyHomeBackupStatus: vi.fn(async () => ({ items: [], active: null, latest: null })),
    updateMyHomeBackupSettings: vi.fn(async () => settings),
    requestMyHomeBackup: vi.fn(async () => pending),
    getMySSDSyncSettings: vi.fn(async () => { state.ssdCalls.push("settings"); return {}; }),
    requestMySSDSync: vi.fn(async () => { state.ssdCalls.push("sync"); return {}; }),
  };
});
afterEach(cleanup);

describe("个人空间 Home 备份", () => {
  it("提交后立即回读，排队不刷新上次成功，且不调用旧 SSD 接口", async () => {
    render(<App />);
    await screen.findByText("尚未成功备份");
    fireEvent.click(screen.getByRole("button", { name: "立即备份" }));
    await waitFor(() => expect(state.api.requestMyHomeBackup).toHaveBeenCalledTimes(1));
    expect(state.api.getMyHomeBackupStatus).toHaveBeenCalled();
    expect(screen.getByText("尚未成功备份")).toBeInTheDocument();
    expect(state.ssdCalls).toEqual([]);
  });

  it("失败保留上次成功时间并可重试", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_success_at: "2026-11-20T00:00:00Z" });
    state.api.getMyHomeBackupStatus.mockResolvedValue({ items: [failed], active: null, latest: failed });
    render(<App />);
    expect(await screen.findByText(/最近：FAILED/)).toBeInTheDocument();
    expect(screen.queryByText("尚未成功备份")).not.toBeInTheDocument();
    expect(screen.getAllByText(/2026/).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "立即备份" })).toBeEnabled();
  });

  it("未配置/服务不可用时禁用并要求先配置", async () => {
    state.api.getMyHomeBackupSettings.mockRejectedValue(new ApiError({ status: 404, code: "NOT_FOUND", message: "not configured" }));
    render(<App />);
    expect(await screen.findByText("Home 备份暂不可用")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "立即备份" })).not.toBeInTheDocument();
  });
});
