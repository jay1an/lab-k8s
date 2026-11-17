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
