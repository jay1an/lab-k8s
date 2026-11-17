import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";
import { refreshPortalData } from "../lib/refresh";

const member = observed.admin_users.find((u) => u.subject.username === "r8-member")!;
const admin = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...admin, subject: { ...admin.subject, is_admin: true }, csrf_token: "qa-only", pools: [], grants: [] };
const GIB = 1024 ** 3;
const ready = {
  ...member,
  limits: { ...member.limits, home_bytes: 100 * GIB },
  home: { ...member.home, status: "READY", quota: { configured: true, hard_limit_bytes: 100 * GIB, used_bytes: 10 * GIB, enforce: "project_quota" } },
};
const provisional = {
  ...ready,
  limits: { ...ready.limits, home_bytes: 150 * GIB },
  home: { ...ready.home, status: "PROVISIONING", quota: { ...ready.home.quota, hard_limit_bytes: 100 * GIB } },
};
const effective = {
  ...provisional,
  home: { ...provisional.home, status: "READY", quota: { ...provisional.home.quota, hard_limit_bytes: 150 * GIB } },
};

beforeEach(() => {
  window.history.replaceState({}, "", import.meta.env.BASE_URL + "admin/users/" + member.subject.coder_user_id);
});
afterEach(() => cleanup());

describe("Home 保存后目标/实际生效状态", () => {
  it("缩容低于已用量时前端明确拒绝并保留输入", async () => {
    const adminUpdateUser = vi.fn(async () => ready);
    state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), adminGetUser: vi.fn(async () => ready), adminUpdateUser, getMeta: vi.fn() };
    render(<App />);
    const home = (await screen.findByLabelText(/Home 容量/)) as HTMLInputElement;
    fireEvent.change(home, { target: { value: "5" } });
    fireEvent.change(document.querySelector('input[maxlength="500"]') as HTMLInputElement, { target: { value: "shrink" } });
    fireEvent.click(screen.getByRole("button", { name: "保存额度" }));
    expect(await screen.findByText("目标上限不能小于 Home 已用容量；请先清理或选择更大的容量。")).toBeInTheDocument();
    expect(adminUpdateUser).not.toHaveBeenCalled();
    expect((screen.getByLabelText(/Home 容量/) as HTMLInputElement).value).toBe("5");
    expect((document.querySelector('input[maxlength="500"]') as HTMLInputElement).value).toBe("shrink");
  });

  it("PATCH 后显示调整中，回读一致后显示已生效", async () => {
    const adminGetUser = vi.fn().mockResolvedValueOnce(ready).mockResolvedValue(provisional);
    const adminUpdateUser = vi.fn(async () => provisional);
    state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), adminGetUser, adminUpdateUser, getMeta: vi.fn() };
    render(<App />);
    const home = (await screen.findByLabelText(/Home 容量/)) as HTMLInputElement;
    fireEvent.change(home, { target: { value: "150" } });
    fireEvent.change(document.querySelector('input[maxlength="500"]') as HTMLInputElement, { target: { value: "resize" } });
    fireEvent.click(screen.getByRole("button", { name: "保存额度" }));
    await waitFor(() => expect(adminUpdateUser).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("Home 调整中")).toBeInTheDocument();
    expect(screen.getAllByText("150 GiB").length).toBeGreaterThan(0);
    expect(screen.getAllByText("100 GiB").length).toBeGreaterThan(0);

    adminGetUser.mockResolvedValue(effective);
    await act(async () => {
      refreshPortalData();
      await Promise.resolve();
    });
    await waitFor(() => expect(screen.getByText("Home 已生效")).toBeInTheDocument());
  });
});
