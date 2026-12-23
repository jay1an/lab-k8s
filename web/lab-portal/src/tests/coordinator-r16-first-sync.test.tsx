import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const admin = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa", pools: [], grants: [], home: { ...admin.home, status: "READY", quota: { ...admin.home.quota, configured: true } } };
const settings = { enabled: true, frequency: "daily", last_attempt_at: "2026-11-19T01:00:00Z", last_success_at: null, target_configured: true, target_state: "READY" };
const activeTask = { backup_id: "t1", status: "PENDING", trigger: "manual", created_at: "2026-11-19T02:00:00Z" };

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/storage");
  state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(), getMyHomeBackupSettings: vi.fn(async () => settings), getMyHomeBackupStatus: vi.fn(async () => ({ items: [activeTask], active: activeTask, latest: null })), updateMyHomeBackupSettings: vi.fn(), requestMyHomeBackup: vi.fn() };
});
afterEach(cleanup);

describe("个人磁盘", () => {
  it("共享容量、未知已用、未成功同步与排队状态如实显示", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { name: "个人磁盘", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText("暂无用量记录")).toBeVisible();
    expect(screen.queryByRole("meter", { name: "个人盘使用量" })).toBeNull();
    expect(screen.getByText(/你的工作区共用这块盘/)).toBeInTheDocument();
    expect(await screen.findByText("尚未成功备份")).toBeInTheDocument();
    expect(screen.getByText(/排队中/)).toBeInTheDocument();
    expect(screen.queryByText("0 B")).not.toBeInTheDocument();
  });
});


describe("coordinator R16 actual sync controls", () => {
 it("allows the first manual sync when no task exists", async () => {
  state.api.getMyHomeBackupSettings.mockResolvedValue(settings);
  state.api.getMyHomeBackupStatus.mockResolvedValue({ items: [], active: null, latest: null });
  state.api.requestMyHomeBackup.mockResolvedValue(activeTask);
  render(<App />);
  await screen.findByText("尚未成功备份");
  const button=screen.getByRole("button", { name: "立即备份" });
  expect(button).toBeEnabled();
  fireEvent.click(button);
  await waitFor(() => expect(state.api.requestMyHomeBackup).toHaveBeenCalledTimes(1));
 });
});
