import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any, body: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const base = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...base, subject: { ...base.subject, tier: "basic" }, csrf_token: "qa", grants: [], pools: [{ id: "gpu-standard", open: true, requires_approval_for: ["basic"], max_lease_seconds: 86400 }], home: { ...base.home, status: "READY", quota: { ...base.home.quota, configured: true } }, usage: { limits: { cpu_millicores: 8000, memory_bytes: 16 * 1024 ** 3 }, usage: { cpu_millicores: 0, memory_bytes: 0 }, reserved: { cpu_millicores: 0, memory_bytes: 0 }, effective: { cpu_millicores: 8000, memory_bytes: 16 * 1024 ** 3 }, usage_source: "ledger" } };
beforeEach(() => {
  window.history.replaceState({}, "", "/lab/requests/new?pool=gpu-standard");
  state.body = null;
  state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(), createRequest: vi.fn(async (body: any) => { state.body = body; return { id: "req-1", status: "pending", gpu_scope: "tier_extra", spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: body.gpu_count ?? 1, gpu_premium: 0 }, pool: body.pool, duration_seconds: body.duration_seconds, created_at: "2026-12-06T00:00:00Z", updated_at: "2026-12-06T00:00:00Z" }; }) };
});
afterEach(cleanup);

describe("R38 按等级申请 GPU", () => {
  it("不显示型号/vCPU/内存/卡数，提交 gpu_tier 与单卡派生", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "新建申请" });
    expect(screen.queryByLabelText(/GPU 型号/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("整卡数量")).toHaveValue(1);
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "2" } });
    expect(screen.queryByLabelText(/^CPU 上限|CPU/)).not.toBeInTheDocument();
    expect(screen.getByText(/申请额外 GPU/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: "tier request" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    await waitFor(() => expect(state.body).not.toBeNull());
    expect(state.body.gpu_tier).toBe("standard");
    expect(state.body.gpu_count).toBe(2);
    expect(state.body.gpu).toBeUndefined();
    expect(state.body.spec).toBeUndefined();
    expect(screen.getByText(/额外 2 张/)).toBeInTheDocument();
  });

  it("申请 4 张时原值送达，摘要显示 4 张", async () => {
    state.api.getMe.mockResolvedValue({ ...me, grants: [], subject: { ...me.subject, tier: "basic" } });
    render(<App />);
    await screen.findByText("申请额外 GPU");
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: "four cards" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    await waitFor(() => expect(state.body).not.toBeNull());
    expect(state.body.gpu_count).toBe(4);
    expect(screen.getByText(/额外 4 张/)).toBeInTheDocument();
  });

  it("CPU 表单仍保留 vCPU/内存", async () => {
    window.history.replaceState({}, "", "/lab/requests/new?pool=cpu");
    state.api.getMe.mockResolvedValue({ ...me, pools: [{ id: "cpu", open: true, requires_approval_for: [], max_lease_seconds: 86400 }] });
    render(<App />);
    await screen.findByText("CPU 池无需审批");
    expect(screen.getByText(/账号资源占用/)).toBeInTheDocument();
  });
});
