import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";
import { ApiError } from "../api/client";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const admin = observed.admin_users.find((user) => user.subject.username === "r8-admin")!;
const member = observed.admin_users.find((user) => user.subject.username === "r8-member")!;
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa" };
const requester = { ...member, limits: { ...member.limits, gpu_standard: 0, gpu_premium: 0 } };
const request = {
  id: "req-r56",
  subject_id: requester.subject.coder_user_id,
  status: "PENDING",
  spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 2, gpu_premium: 0 },
  duration_seconds: 3600,
  reason: "训练 T4",
  pool: "gpu-standard",
  gpu_scope: "tier",
  gpu_tier: "standard",
  created_at: "2026-12-22T00:00:00Z",
  subject: requester.subject,
};

function installApi(overrides: Record<string, unknown> = {}) {
  state.api = {
    getMe: vi.fn(async () => me),
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(),
    listGPUTypes: vi.fn(async () => ({ items: [], tiers: {} })),
    adminListRequests: vi.fn(async () => ({ items: [request], next_cursor: null })),
    adminGetUser: vi.fn(async () => requester),
    approveRequest: vi.fn(async () => ({ request: { ...request, status: "APPROVED" }, grant: {} })),
    adminUpdateUser: vi.fn(),
    ...overrides,
  };
}

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/admin/approvals");
  installApi();
});
afterEach(cleanup);

describe("R56 GPU 审批上限", () => {
  it("显示当前上限、所需上限与期限；显式勾选后一起提交最小调整", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "审批" }));
    const checkbox = await screen.findByRole("checkbox", { name: /同时将账号上限提高到 2 张/ });
    expect(screen.getByText(/当前上限：0 张/)).toBeInTheDocument();
    expect(screen.getByText(/本次所需上限：2 张/)).toBeInTheDocument();
    expect(screen.getByText(/授权到：/)).toBeInTheDocument();
    expect(screen.getByText(/提高后会保持/)).toBeInTheDocument();
    expect(screen.getByText(/本次授权会到期/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "批准并签发授权" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/决定说明/), { target: { value: "同意，同步提高上限" } });
    fireEvent.click(checkbox);
    expect(screen.getByRole("button", { name: "批准并签发授权" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "批准并签发授权" }));
    await waitFor(() => expect(state.api.approveRequest).toHaveBeenCalledTimes(1));
    const body = state.api.approveRequest.mock.calls[0][1];
    expect(body).toMatchObject({ gpu_count: 2, gpu_limit_change: { pool: "gpu-standard", expected: 0, desired: 2 } });
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled();
  });

  it("账号上限足够时走普通审批，不发送调整字段", async () => {
    const enough = { ...requester, limits: { ...requester.limits, gpu_standard: 2 } };
    installApi({ adminGetUser: vi.fn(async () => enough) });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "审批" }));
    expect(await screen.findByText(/账号上限保持 2 张/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/决定说明/), { target: { value: "普通批准" } });
    fireEvent.click(screen.getByRole("button", { name: "批准并签发授权" }));
    await waitFor(() => expect(state.api.approveRequest).toHaveBeenCalledTimes(1));
    const body = state.api.approveRequest.mock.calls[0][1];
    expect(body).not.toHaveProperty("gpu_limit_change");
    expect(body).toMatchObject({ gpu_count: 2 });
  });

  it("上限并发变化后重新读取并要求再次确认，不自动重放批准", async () => {
    const changed = { ...requester, limits: { ...requester.limits, gpu_standard: 1 } };
    let reads = 0;
    installApi({
      adminGetUser: vi.fn(async () => (++reads === 1 ? requester : changed)),
      approveRequest: vi.fn()
        .mockRejectedValueOnce(new ApiError({ status: 409, code: "CONFLICT", message: "changed", details: { reason: "gpu_limit_changed", pool: "gpu-standard", current: 1, required: 2 } }))
        .mockResolvedValueOnce({ request: { ...request, status: "APPROVED" }, grant: {} }),
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "审批" }));
    await screen.findByRole("checkbox", { name: /同时将账号上限提高到 2 张/ });
    fireEvent.change(screen.getByLabelText(/决定说明/), { target: { value: "先尝试批准" } });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "批准并签发授权" }));
    expect(await screen.findByText("账号上限已变化")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/当前上限：1 张/)).toBeInTheDocument());
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(screen.getByRole("button", { name: "批准并签发授权" })).toBeDisabled();
    expect(state.api.approveRequest).toHaveBeenCalledTimes(1);
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled();
    expect(state.api.adminGetUser).toHaveBeenCalledTimes(2);
  });
});
