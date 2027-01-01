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

it('双机训练只能部分批准已有卡数组合，不能选择三张', async () => {
  const run = { ...request, spec: { ...request.spec, gpu_standard: 4 }, gpu_scope: 'training' }
  const profile = {
    gpu_type_id: 'future-gpu', gpu_tier: 'standard', environment: 'pytorch', max_cards: 2,
    product: 'Future GPU', visible_memory_mib: 40960, python: '3.13', cuda: '12.8',
    pytorch: '2.7.1', cudnn: '9.7', compute_capability: '8.0', pairs: [{cards: 4, slots: []}],
  }
  installApi({
    adminListRequests: vi.fn(async () => ({items: [run], next_cursor: null})),
    trainingCapabilities: vi.fn(async () => ({
      enabled: true, max_active: 1, gpu_count: 1, max_minutes: 1440, profiles: [profile],
    })),
    getTrainingJob: vi.fn(), cancelTraining: vi.fn(), submitTraining: vi.fn(),
    listTrainingJobs: vi.fn(async () => ({items: []})),
  })
  render(<App />)
  fireEvent.click(await screen.findByRole('button',{name:'审批'}))
  const count = await screen.findByRole('combobox', {name: /批准 GPU 卡数/}) as HTMLSelectElement
  expect(Array.from(count.options, option => option.value)).toEqual(['1', '2', '4'])
  expect(count).toHaveValue('4')
  fireEvent.change(count, {target: {value: '2'}})
  fireEvent.change(screen.getByLabelText(/决定说明/), {target: {value: '本次先用两张'}})
  fireEvent.click(screen.getByRole('button', {name: '批准并签发授权'}))
  await waitFor(() => expect(state.api.approveRequest).toHaveBeenCalledTimes(1))
  expect(state.api.approveRequest.mock.calls[0][1]).toMatchObject({gpu_count: 2})
})

it("批准单次训练用总卡数和实际申请分钟，不上调工作区权限", async () => {
  const run = {...request, gpu_scope:'training', duration_seconds:7500}
  installApi({adminListRequests:vi.fn(async () => ({items:[run], next_cursor:null}))})
  render(<App />)
  fireEvent.click(await screen.findByRole('button',{name:'审批'}))
  expect(await screen.findByText(/单次运行上限/)).toBeInTheDocument()
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText(/决定说明/),{target:{value:'一次双卡训练'}})
  fireEvent.click(screen.getByRole('button',{name:'批准并签发授权'}))
  await waitFor(()=>expect(state.api.approveRequest).toHaveBeenCalledTimes(1))
  const body = state.api.approveRequest.mock.calls[0][1]
  expect(body).toMatchObject({gpu_count:2, run_seconds:7500})
  expect(body).not.toHaveProperty('gpu_limit_change')
  expect(Date.parse(body.valid_until)-Date.parse(body.valid_from)).toBe(86400_000)
})

it('缩短一次训练的时长与卡数，保留启动时段，不调整工作区额度', async () => {
  const run = { ...request, gpu_scope:'training', duration_seconds:7500 }
  installApi({adminListRequests:vi.fn(async () => ({items:[run], next_cursor:null}))})
  render(<App />)
  fireEvent.click(await screen.findByRole('button',{name:'审批'}))
  fireEvent.change(screen.getByLabelText(/决定说明/),{target:{value:'先跑一次单卡验证'}})
  const limit = screen.getByLabelText(/单次运行上限/)
  const submit = screen.getByRole('button',{name:'批准并签发授权'})
  expect(limit).toHaveValue(125)
  for (const value of ['126','0','1.3','']) {
    fireEvent.change(limit,{target:{value}})
    expect(submit).toBeDisabled()
  }
  fireEvent.change(limit,{target:{value:'5'}})
  fireEvent.change(screen.getByLabelText(/批准 GPU 卡数/),{target:{value:'1'}})
  fireEvent.click(submit)
  await waitFor(()=>expect(state.api.approveRequest).toHaveBeenCalledTimes(1))
  const body = state.api.approveRequest.mock.calls[0][1]
  expect(body).toMatchObject({gpu_count:1, run_seconds:300})
  expect(body).not.toHaveProperty('gpu_limit_change')
  expect(Date.parse(body.valid_until)-Date.parse(body.valid_from)).toBe(86400_000)
})

describe("GPU 审批上限", () => {
  it("旧申请无法覆盖学生权限，现有额度内仍可少批", async () => {
    const managed = { ...requester, gpu_access_managed: true, limits: { ...requester.limits, gpu_standard: 1 } };
    installApi({ adminGetUser: vi.fn(async () => managed) });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "审批" }));
    expect(await screen.findByText(/不能提高学生的长期额度/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/决定说明/), { target: { value: "按现有额度使用" } });
    const approve = screen.getByRole("button", { name: "批准并签发授权" });
    expect(approve).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/批准 GPU 卡数/), { target: { value: "1" } });
    expect(approve).toBeEnabled();
    fireEvent.click(approve);
    await waitFor(() => expect(state.api.approveRequest).toHaveBeenCalledTimes(1));
    const body = state.api.approveRequest.mock.calls[0][1];
    expect(body.gpu_count).toBe(1);
    expect(body).not.toHaveProperty("gpu_limit_change");
  });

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

describe("审批只使用当前申请所需的条件", () => {
  it.each([false,true])("拒绝不要求提高上限或读取成功，读取失败 %s", async (failed) => {
    const reject = vi.fn(async () => ({ ...request,status:"REJECTED" }));
    installApi({ rejectRequest:reject, ...(failed ? {adminGetUser:vi.fn().mockRejectedValue(new Error("offline"))} : {}) });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", {name:"审批"}));
    if (!failed) await screen.findByRole("checkbox");
    fireEvent.click(screen.getByRole("button",{name:"改为拒绝"}));
    fireEvent.change(screen.getByLabelText(/决定说明/), { target:{ value:"  请先确认训练时间  " } });
    const button = screen.getByRole("button",{name:"拒绝申请"});
    expect(button).toBeEnabled();
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(reject).toHaveBeenCalledTimes(1));
    expect(reject).toHaveBeenCalledWith(request.id,"请先确认训练时间",expect.any(String));
    expect(state.api.approveRequest).not.toHaveBeenCalled();
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled();
  });

  it("只批 1 张额外卡，按点击时间签发完整时长，不调整基础上限", async () => {
    const more = {...request,gpu_scope:"tier_extra"};
    installApi({adminListRequests:vi.fn(async () => ({items:[more]})),adminGetUser:vi.fn(async()=>({...requester,limits:{...requester.limits,gpu_standard:1}}))});
    render(<App />);
    fireEvent.click(await screen.findByRole("button",{name:"审批"}));
    const field = await screen.findByLabelText(/批准 GPU 卡数/);
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    fireEvent.change(field,{target:{value:"1"}});
    fireEvent.change(screen.getByLabelText(/决定说明/),{target:{value:"训练一小时"}});
    const before=Date.now();
    fireEvent.click(screen.getByRole("button",{name:"批准并签发授权"}));
    await waitFor(()=>expect(state.api.approveRequest).toHaveBeenCalledTimes(1));
    const body=state.api.approveRequest.mock.calls[0][1];
    expect(body).toMatchObject({gpu_count:1});
    expect(body).not.toHaveProperty("gpu_limit_change");
    expect(Date.parse(body.valid_from)).toBeGreaterThanOrEqual(before);
    expect(Date.parse(body.valid_until)-Date.parse(body.valid_from)).toBe(3600000);
  });

  it("缩短授权时按北京时间提交，拒绝无效或超过申请时长的区间", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("button",{name:"审批"}));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.click(screen.getByRole("button",{name:"自定义时段"}));
    fireEvent.change(screen.getByLabelText(/决定说明/),{target:{value:"预约练习"}});
    const go=screen.getByRole("button",{name:"批准并签发授权"});
    const from=screen.getByLabelText(/生效时间/), until=screen.getByLabelText(/到期时间/);
    for(const [a,b] of [["2000-01-01T12:00","2000-01-01T12:45"],["2099-01-01T12:00","2099-01-01T13:01"],["2099-01-01T12:00","2099-01-01T11:58"],["2099-01-01T12:00",""]]) {
      fireEvent.change(from,{target:{value:a}});
      fireEvent.change(until,{target:{value:b}});
      expect(go).toBeDisabled();
    }
    expect(state.api.approveRequest).not.toHaveBeenCalled();
    fireEvent.change(until,{target:{value:"2099-01-01T12:45"}});
    fireEvent.click(go);
    await waitFor(()=>expect(state.api.approveRequest).toHaveBeenCalledTimes(1));
    expect(state.api.approveRequest.mock.calls[0][1]).toMatchObject({valid_from:"2099-01-01T04:00:00.000Z", valid_until:"2099-01-01T04:45:00.000Z"});
  });

  it("切换或重填张数后不能沿用先前上限确认", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("button",{name:"审批"}));
    fireEvent.click(await screen.findByRole("checkbox"));
    fireEvent.change(screen.getByLabelText(/批准 GPU 卡数/),{target:{value:"1"}});
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button",{name:"改为拒绝"}));
    fireEvent.click(screen.getByRole("button",{name:"改为批准"}));
    expect(await screen.findByRole("checkbox")).not.toBeChecked();
  });
});
