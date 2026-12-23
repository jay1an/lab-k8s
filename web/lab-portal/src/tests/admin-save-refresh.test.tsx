import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const member = observed.admin_users.find((u) => u.subject.username === "r8-member")!;
const admin = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa-only", pools: [], grants: [] };
const normalized = {
  ...member,
  limits: { ...member.limits, cpu_millicores: 12500, memory_bytes: 32 * 1024 ** 3, home_bytes: 50 * 1024 ** 3 },
  home: { ...member.home, status: "NOT_CONFIGURED" },
};
const reason = 'input[maxlength="500"]';

beforeEach(() => {
  window.history.replaceState({}, "", import.meta.env.BASE_URL + "admin/users/" + member.subject.coder_user_id);
});
afterEach(() => cleanup());

describe("真实保存后刷新显示服务端归一化值", () => {
  it("保存额度后重新读取成员详情并显示归一化结果", async () => {
    const adminGetUser = vi.fn().mockResolvedValueOnce(member).mockResolvedValue(normalized);
    const adminUpdateUser = vi.fn(async () => normalized);
    state.api = {
      getMe: vi.fn(async () => me),
      setCsrfToken: vi.fn(),
      adminGetUser,
      adminUpdateUser,
      getMeta: vi.fn(async () => ({ service: "lab-policy", contract_version: "1.1.0", policy_version: "test" })),
    };
    const view = render(<App />);
    try {
      await waitFor(() => expect(document.querySelector(reason)).not.toBeNull());
      const cpu = document.querySelector("input[type=number]") as HTMLInputElement;
      fireEvent.change(cpu, { target: { value: "12" } });
      fireEvent.change(document.querySelector(reason) as HTMLInputElement, { target: { value: "normalize this" } });
      fireEvent.click(document.querySelector("button.btn-primary") as HTMLButtonElement);
      await waitFor(() => expect(adminUpdateUser).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(adminGetUser.mock.calls.length).toBeGreaterThanOrEqual(2));
      await waitFor(() => expect((document.querySelector("input[type=number]") as HTMLInputElement).value).toBe("12.5"));
      expect((document.querySelector(reason) as HTMLInputElement).value).toBe("");
    } finally {
      view.unmount();
    }
  });
});

describe('管理员只提交有意修改的字段', () => {
  const editor = async () => {
    state.api = {
      getMe:vi.fn(async()=>me), setCsrfToken:vi.fn(), getMeta:vi.fn(),
      adminGetUser:vi.fn(async()=>member), adminUpdateUser:vi.fn(async()=>member)
    }
    const view=render(<App/>)
    fireEvent.change(await view.findByLabelText(/变更原因/),{target:{value:'测试修改'}})
    return view
  }
  it('停用前可取消，只调整状态时不覆盖额度', async () => {
    const view=await editor()
    fireEvent.change(view.getByLabelText(/门户账号状态/),{target:{value:'suspended'}})
    const save=view.getByRole('button',{name:'保存额度'})
    fireEvent.click(save)
    const modal=await view.findByRole('dialog')
    expect(modal).toHaveTextContent(member.subject.username)
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
    fireEvent.click(view.getByRole('button',{name:'返回'}))
    expect(view.queryByRole('dialog')).toBeNull()
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
    fireEvent.click(save)
    fireEvent.click(await view.findByRole('button',{name:'确认停用'}))
    await waitFor(()=>expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1))
    expect(state.api.adminUpdateUser.mock.calls[0][1]).toEqual({status:'suspended',reason:'测试修改'})
  })
  it('仅提交预算，保留未编辑的字段，不虚构账号状态调整', async () => {
    const view=await editor()
    fireEvent.change(view.getByLabelText(/CPU 上限/),{target:{value:'1.25'}})
    fireEvent.click(view.getByRole('button',{name:'保存额度'}))
    await waitFor(()=>expect(state.api.adminUpdateUser).toHaveBeenCalledTimes(1))
    expect(state.api.adminUpdateUser.mock.calls[0][1]).toEqual({
      limits:{...member.limits,cpu_millicores:1250},reason:'测试修改'
    })
  })
  it.each([[/标准 GPU 上限/,'0.5'],[/并发工作区数/,'-1'],[/个人磁盘容量/,'100.0001']])('拒绝无效的数值 %s', async (field,value) => {
    const view=await editor()
    fireEvent.change(view.getByLabelText(field),{target:{value}})
    fireEvent.click(view.getByRole('button',{name:'保存额度'}))
    await view.findByRole('alert')
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
  })
  it('刷新遇到别处更新的预算时，保留未保存草稿但不允许直接覆盖', async () => {
    const view=await editor()
    fireEvent.change(view.getByLabelText(/CPU 上限/),{target:{value:'4'}})
    state.api.adminGetUser.mockResolvedValue(normalized)
    fireEvent.click(view.getByRole('button',{name:'刷新成员'}))
    await view.findByText('成员设置已更新')
    expect(view.getByLabelText(/CPU 上限/)).toHaveValue(4)
    expect(view.getByRole('button',{name:'保存额度'})).toBeDisabled()
    fireEvent.click(view.getByRole('button',{name:'载入新设置'}))
    expect(view.getByLabelText(/CPU 上限/)).toHaveValue(12.5)
    expect(state.api.adminUpdateUser).not.toHaveBeenCalled()
  })
})
