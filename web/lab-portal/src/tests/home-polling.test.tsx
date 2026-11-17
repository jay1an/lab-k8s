import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  calls: 0,
  getMe: vi.fn(),
  setCsrfToken: vi.fn(),
}));

vi.mock("../api", () => ({
  createPortalApi: vi.fn(async () => ({ getMe: state.getMe, setCsrfToken: state.setCsrfToken })),
  readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }),
  clearPreviewMode: vi.fn(),
}));

import { PortalProvider, usePortal } from "../portal/PortalProvider";

function session(status: "PROVISIONING" | "READY") {
  return {
    subject: { coder_user_id: "u1", username: "u1", tier: "basic", is_admin: false, status: "active" },
    csrf_token: "csrf",
    usage: {},
    home: { coder_user_id: "u1", status, quota: { configured: true, hard_limit_bytes: 100 * 1024 ** 3, used_bytes: null, enforce: "unknown" }, updated_at: "2026-11-17T00:00:00Z" },
    pools: [],
    grants: [],
  };
}
function Probe() {
  const { me } = usePortal();
  return <span data-testid="status">{me?.home.status ?? "loading"}</span>;
}

beforeEach(() => {
  vi.useFakeTimers();
  state.calls = 0;
  state.getMe.mockReset();
  state.setCsrfToken.mockReset();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("Home PROVISIONING 有界轮询", () => {
  it("处理中自动轮询到 READY", async () => {
    state.getMe.mockImplementation(async () => {
      state.calls += 1;
      return state.calls === 1 ? session("PROVISIONING") : session("READY");
    });
    render(
      <PortalProvider>
        <Probe />
      </PortalProvider>,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(screen.getByTestId("status").textContent).toBe("PROVISIONING");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(screen.getByTestId("status").textContent).toBe("READY");
  });

  it("卸载后停止轮询", async () => {
    state.getMe.mockResolvedValue(session("PROVISIONING"));
    const view = render(
      <PortalProvider>
        <Probe />
      </PortalProvider>,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    const before = state.calls;
    view.unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20000);
    });
    expect(state.calls).toBe(before);
  });
});
