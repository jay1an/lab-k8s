import { readyRequestButton } from './readyRequestButton'
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";
import { ApiError } from "../api";

const admin = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const t4 = { type_id: "tesla-t4-16gb", vendor: "NVIDIA", product_name: "Tesla T4", memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3, tier: "standard", whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, total: 4, available: 4 };
const me = { ...admin, subject: { ...admin.subject, tier: "basic" }, csrf_token: "qa", grants: [], home: { ...admin.home, status: "READY", quota: { ...admin.home.quota, configured: true } }, pools: [{ id: "gpu-standard", open: true, requires_approval_for: ["basic"], max_lease_seconds: 86400 }], usage: { limits: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3 }, usage: { cpu_millicores: 0, memory_bytes: 0 }, reserved: { cpu_millicores: 0, memory_bytes: 0 }, effective: { cpu_millicores: 2000, memory_bytes: 4 * 1024 ** 3 }, usage_source: "ledger" } };
const existing = { id: "old-request", subject_id: me.subject.coder_user_id, status: "pending", spec: { cpu_millicores: 4000, memory_bytes: 16 * 1024 ** 3, gpu_standard: 1, gpu_premium: 0, gpu_type_id: "tesla-t4-16gb" }, duration_seconds: 21600, created_at: "2026-11-26T00:00:00Z", updated_at: "2026-11-26T00:00:00Z" };

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/requests/new?pool=gpu-standard");
  state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(), listGPUTypes: vi.fn(async () => ({ items: [t4] })), createRequest: vi.fn() };
});
afterEach(cleanup);

async function fill() {
  await screen.findByRole("heading", { name: "新建申请" });
  fireEvent.change(screen.getByLabelText(/申请用途|用途/), { target: { value: "gpu request" } });
  await readyRequestButton();
}

describe("需审批场景的 409", () => {
  it("未知 409 正常报错，草稿保留，不显示提交成功", async () => {
    state.api.createRequest.mockRejectedValue(new ApiError({ status: 409, code: "CONFLICT", message: "some other conflict", details: { reason: "quota_conflict" } }));
    render(<App />);
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("申请已提交")).not.toBeInTheDocument();
    expect((screen.getByLabelText(/申请用途|用途/) as HTMLTextAreaElement).value).toBe("gpu request");
  });

  it("有效已有请求的幂等回放仍显示已存在，不创建新申请", async () => {
    state.api.createRequest.mockRejectedValue(new ApiError({ status: 409, code: "CONFLICT", message: "duplicate", body: existing }));
    render(<App />);
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    await waitFor(() => expect(screen.getByText("该资源池已有待审批申请")).toBeInTheDocument());
    expect(state.api.createRequest).toHaveBeenCalledTimes(1);
  });
});

describe("额外 GPU 申请防误填", () => {
  it.each(["0","17","1.5",""])("不自动修正数量 %s，也不提交", async count => {
    render(<App />);
    await fill();
    fireEvent.change(screen.getByLabelText("整卡数量"), {target:{value:count}});
    fireEvent.click(screen.getByRole("button", {name:"提交申请"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("1 至 16");
    expect(state.api.createRequest).not.toHaveBeenCalled();
  });
  it("工作区申请不会被同一资源池的训练申请拦住", async () => {
    const task = {...existing, pool:"gpu-standard", gpu_scope:"training",status:"PENDING"}
    state.api.listMyRequests = vi.fn(async () => ({items:[task]}))
    state.api.createRequest.mockRejectedValue(new ApiError({status:409,code:"CONFLICT",message:"unrelated",body:task}))
    render(<App />)
    await fill()
    fireEvent.click(screen.getByRole("button", {name:"提交申请"}))
    expect(await screen.findByRole("alert")).toBeInTheDocument()
    expect(screen.queryByRole("link",{name:"查看申请"})).toBeNull()
    expect(screen.getByLabelText(/申请用途/)).toHaveValue("gpu request")
  })
  it("可提交两千个中文和扩展字符", async () => {
    const reason = "验".repeat(1999) + "🖥"
    state.api.createRequest.mockResolvedValue({...existing,reason})
    render(<App />)
    await fill()
    fireEvent.change(screen.getByLabelText(/申请用途/), {target:{value:reason}})
    fireEvent.click(screen.getByRole("button", {name:"提交申请"}))
    expect(await screen.findByRole("link",{name:"查看申请"})).toBeInTheDocument()
    expect(state.api.createRequest).toHaveBeenCalledWith(expect.objectContaining({reason}),expect.any(String))
  })
  it("超出两千个字符保留原文并提示", async () => {
    render(<App />);
    await fill();
    fireEvent.change(screen.getByLabelText(/申请用途/), {target:{value:"验".repeat(2001)}});
    fireEvent.click(screen.getByRole("button", {name:"提交申请"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("用途过长");
    expect(state.api.createRequest).not.toHaveBeenCalled();
  });
  it("已有申请时显示实际申请值，避免重复提交", async () => {
    state.api.listMyRequests = vi.fn(async () => ({items:[{...existing, status:"PENDING", pool:"gpu-standard",
      gpu_scope:"tier_extra", spec:{...existing.spec, gpu_standard:3, gpu_type_id:null}}]}));
    render(<App />);
    expect(await screen.findByText(/额外 3 张/)).toBeInTheDocument();
    expect(screen.queryByRole("button",{name:"提交申请"})).toBeNull();
    expect(screen.getByRole("link",{name:"查看申请"})).toHaveAttribute("href","/lab/requests/old-request");
    expect(state.api.createRequest).not.toHaveBeenCalled();
  });
  it("重试相同内容沿用原编号，更改卡数后生成新编号", async () => {
    state.api.createRequest.mockRejectedValue(new Error("network"));
    render(<App />);
    await fill();
    const submit = screen.getByRole("button", {name:"提交申请"});
    for (let i = 0; i < 3; i++) {
      if (i === 2) fireEvent.click(screen.getByRole("button", {name:"增加一张"}));
      fireEvent.click(submit);
      await waitFor(() => expect(submit).toBeEnabled());
    }
    const [[,a],[,b],[body,c]] = state.api.createRequest.mock.calls;
    expect(a).toBeTruthy();
    expect(a).toEqual(b);
    expect(a).not.toEqual(c);
    expect(body).toMatchObject({gpu_scope:"tier_extra",gpu_count:2});
  });
});
