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
    expect(await screen.findByText(/最近：失败/)).toBeInTheDocument();
    expect(screen.queryByText("尚未成功备份")).not.toBeInTheDocument();
    expect(screen.getAllByText(/2026/).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "立即备份" })).toBeEnabled();
  });

  it("未配置/服务不可用时禁用并要求先配置", async () => {
    state.api.getMyHomeBackupSettings.mockRejectedValue(new ApiError({ status: 404, code: "NOT_FOUND", message: "not configured" }));
    render(<App />);
    expect(await screen.findByText("个人磁盘备份暂不可用")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "立即备份" })).not.toBeInTheDocument();
  });

  it("定时无新数据不宣称成功，定时与整体确认时间分开", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_confirmed_success_at: "2026-12-14T00:58:00Z", scheduled: { state: "no_new_data", observed_at: "2026-12-14T02:00:00Z", completed_at: null, last_success_at: "2026-12-14T00:58:00Z", reason_code: "longhorn_reports_no_new_data" } });
    render(<App />);
    await screen.findByText(/定时备份结果/);
    expect(document.querySelector(".backup-scheduled p")!.textContent).toContain("最近一次：无新数据");
    expect(screen.getByText(/本次没有新数据/)).toBeInTheDocument();
    expect(screen.getByText(/定时上次确认成功/)).toBeInTheDocument();
    expect(screen.getByText(/整体上次确认成功/)).toBeInTheDocument();
    expect(screen.queryByText(/本次备份成功/)).not.toBeInTheDocument();
  });

  it("定时失败保留上次成功；未知不推断成功", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_success_at: "2026-12-13T00:00:00Z", last_confirmed_success_at: "2026-12-13T00:00:00Z", scheduled: { state: "failed", observed_at: "2026-12-14T02:00:00Z", completed_at: null, last_success_at: "2026-12-13T00:00:00Z" } });
    const first = render(<App />);
    await screen.findByText(/定时备份结果/);
    expect(document.querySelector(".backup-scheduled p")!.textContent).toContain("最近一次：失败");
    expect(screen.getByText(/定时备份失败/)).toBeInTheDocument();
    first.unmount();
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, scheduled: { state: "unknown", observed_at: "2026-12-14T02:00:00Z", completed_at: null, last_success_at: null } });
    render(<App />);
    await screen.findByText(/定时备份结果/);
    expect(document.querySelector(".backup-scheduled p")!.textContent).toContain("最近一次：未知");
    expect(screen.getByText(/不表示成功/)).toBeInTheDocument();
  });

  it("首次无结果和旧接口有清晰文案", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, scheduled: null });
    const first = render(<App />);
    expect(await screen.findByText(/尚未收到定时备份结果/)).toBeInTheDocument();
    first.unmount();
    state.api.getMyHomeBackupSettings.mockResolvedValue(settings);
    render(<App />);
    expect(await screen.findByText(/尚未提供定时备份结果（旧接口）/)).toBeInTheDocument();
  });


  it("刷新/换盘返回空结果时清空旧成功，失败后可恢复成功", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_confirmed_success_at: "2026-12-14T00:58:00Z", scheduled: { state: "success", observed_at: "2026-12-14T02:00:00Z", completed_at: "2026-12-14T01:59:00Z", last_success_at: "2026-12-14T01:59:00Z" } });
    const first = render(<App />);
    await screen.findByText(/定时备份结果/);
    expect(document.querySelector(".backup-scheduled p")!.textContent).toContain("最近一次：成功");
    first.unmount();
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_confirmed_success_at: null, scheduled: null });
    render(<App />);
    expect(await screen.findByText(/尚未收到定时备份结果/)).toBeInTheDocument();
    expect(screen.queryByText(/最近一次：成功/)).not.toBeInTheDocument();
    cleanup();
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, scheduled: { state: "success", observed_at: "2026-12-14T03:00:00Z", completed_at: "2026-12-14T02:59:00Z", last_success_at: "2026-12-14T02:59:00Z" } });
    render(<App />);
    await screen.findByText(/定时备份结果/);
    expect(document.querySelector(".backup-scheduled p")!.textContent).toContain("最近一次：成功");
  });

  it("旧接口只有手动成功时不推断整体确认成功", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_success_at: "2026-12-12T00:00:00Z" });
    render(<App />);
    expect(await screen.findByText(/旧接口未提供/)).toBeInTheDocument();
    expect(screen.queryByText("尚无已确认成功")).not.toBeInTheDocument();
    expect(screen.getByText(/2026/)).toBeInTheDocument();
  });

  it("显式 null 的确认成功与有值区分", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_confirmed_success_at: null });
    const first = render(<App />);
    expect(await screen.findByText("尚无已确认成功")).toBeInTheDocument();
    first.unmount();
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, last_confirmed_success_at: "2026-12-14T00:58:00Z", scheduled: null });
    render(<App />);
    expect(await screen.findByText(/2026/)).toBeInTheDocument();
  });
  it("自动备份关闭仍显示最近记录但不承诺新备份", async () => {
    state.api.getMyHomeBackupSettings.mockResolvedValue({ ...settings, enabled: false, frequency: "manual", scheduled: { state: "success", observed_at: "2026-12-14T02:00:00Z", completed_at: "2026-12-14T01:59:00Z", last_success_at: "2026-12-14T01:59:00Z" } });
    render(<App />);
    await screen.findByText(/定时备份结果/);
    expect(document.querySelector(".backup-scheduled p")!.textContent).toContain("最近一次：成功");
    expect(screen.getByText(/自动备份当前关闭/)).toBeInTheDocument();
  });
});
