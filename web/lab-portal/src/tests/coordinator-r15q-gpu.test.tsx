import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any, body: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";
import { gpuTypeDisplay } from "../api/gpu";

const admin = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa", grants: [], pools: [{ id: "gpu-standard", open: true, requires_approval_for: ["basic"], max_lease_seconds: 86400, gpu_model: "Tesla T4", gpu_count_total: 4, gpu_count_allocated: 0 }] };
const t4 = { type_id: "tesla-t4-16gb", vendor: "NVIDIA", product_name: "Tesla T4", memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3, tier: "standard", whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, total: 4, available: 4 };
const unsched = { ...t4, type_id: "rtx-4090-24gb", product_name: "RTX 4090", schedulable: false, capacity_known: false, total: null, available: null };

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/requests/new?pool=gpu-standard");
  state.body = null;
  state.api = {
    getMe: vi.fn(async () => me), setCsrfToken: vi.fn(),
    getMeta: vi.fn(async () => ({ service: "lab-policy", contract_version: "1.1.0", policy_version: "test" })),
    listGPUTypes: vi.fn(async () => ({ items: [t4, unsched] })),
    createRequest: vi.fn(async (body: any) => { state.body = body; return { id: "req-1", status: "pending", spec: body.spec, duration_seconds: body.duration_seconds, created_at: "2026-11-19T00:00:00Z", updated_at: "2026-11-19T00:00:00Z" }; }),
  };
});
afterEach(cleanup);

describe("GPU 型号申请表", () => {
  it("提交单一 gpu 型号/整卡数来源，不发送冲突的 spec 计数", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "新建申请" });
    const select = await screen.findByLabelText(/GPU 型号/);
    fireEvent.change(select, { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getByLabelText(/整卡数量/), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: "gpu smoke" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    await waitFor(() => expect(state.body).not.toBeNull());
    expect(state.body.gpu).toEqual({ type_id: "tesla-t4-16gb", count: 2 });
    expect(state.body.spec.gpu_standard).toBe(0);
    expect(state.body.spec.gpu_premium).toBe(0);
  });

  it("不可调度/容量未知的型号不能提交", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "新建申请" });
    const option = await screen.findByRole("option", { name: /RTX 4090/ });
    expect((option as HTMLOptionElement).disabled).toBe(true);
  });
});


describe("coordinator R15Q consumer boundaries", () => {
  it("HTTP failure keeps the typed selection for a retry", async () => {
    state.api.createRequest.mockRejectedValueOnce(new Error("temporary"));
    render(<App />);
    await screen.findByRole("heading", { name: "新建申请" });
    fireEvent.change(await screen.findByLabelText(/GPU 型号/), { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getByLabelText(/整卡数量/), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: "retry me" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "提交申请" })).toBeEnabled());
    expect((screen.getByLabelText(/GPU 型号/) as HTMLSelectElement).value).toBe("tesla-t4-16gb");
    expect((screen.getByLabelText(/整卡数量/) as HTMLInputElement).value).toBe("2");
  });

  it("displays only real visible/nominal memory and unknown type safely", async () => {
    expect(gpuTypeDisplay("tesla-t4-16gb", 1, { ...t4, nominal_memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3 } as any)).toContain("可见显存 15 GiB");
    expect(gpuTypeDisplay(null, 1, null)).toContain("型号未记录/无法确认");
    expect(gpuTypeDisplay("legacy", 1, null)).toContain("目录无此型号");
  });

  it("does not allow an exact-card request from a mixed-card node", async () => {
    state.api.listGPUTypes.mockResolvedValue({ items: [{ ...t4, mixed_card_node: true }] });
    render(<App />);
    await screen.findByRole("heading", { name: "新建申请" });
    const option = await screen.findByRole("option", { name: /Tesla T4/ });
    expect((option as HTMLOptionElement).disabled).toBe(true);
  });
});
