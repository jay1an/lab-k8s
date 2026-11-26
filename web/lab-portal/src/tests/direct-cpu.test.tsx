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
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa", grants: [], home: { ...admin.home, status: "READY", quota: { ...admin.home.quota, configured: true } }, pools: [{ id: "cpu", open: true, requires_approval_for: [], max_lease_seconds: 86400 }], usage: { limits: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3, max_workspaces: 2 }, usage: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3, workspaces: 2 }, reserved: { cpu_millicores: 0, memory_bytes: 0 }, effective: { cpu_millicores: 0, memory_bytes: 0 }, usage_source: "ledger" } };

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/requests/new?pool=cpu");
  state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(), listGPUTypes: vi.fn(async () => ({ items: [] })), createRequest: vi.fn() };
});
afterEach(cleanup);

describe("直接可用 CPU 池", () => {
  it("不进入开通审批 POST，提示额度与联系管理员", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "新建申请" });
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: "cpu" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    await waitFor(() => expect(screen.getByText("CPU 池无需审批")).toBeInTheDocument());
    expect(state.api.createRequest).not.toHaveBeenCalled();
    expect(screen.getByText(/联系管理员提高额度/)).toBeInTheDocument();
  });
});
