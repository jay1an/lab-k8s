import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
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

import { PORTAL_REFRESH_EVENT, refreshPortalData } from "../lib/refresh";
import { PortalProvider, usePortal } from "../portal/PortalProvider";
import { useVisibleMeRefresh } from "../hooks/useVisibleMeRefresh";

function session(status: "NOT_CONFIGURED" | "PROVISIONING" | "READY") {
  return {
    subject: { coder_user_id: "u1", username: "u1", tier: "basic", is_admin: false, status: "active" },
    csrf_token: "csrf",
    usage: {},
    home: {
      coder_user_id: "u1", status,
      quota: {
        configured: status !== "NOT_CONFIGURED",
        hard_limit_bytes: status === "NOT_CONFIGURED" ? null : 100 * 1024 ** 3,
        used_bytes: null, enforce: "unknown",
      },
      updated_at: "2026-11-17T00:00:00Z",
    },
    pools: [],
    grants: [],
  };
}
function Probe() {
  const { me } = usePortal();
  useVisibleMeRefresh();
  return <span data-testid="status">{me?.home.status ?? "loading"}</span>;
}

beforeEach(() => {
  vi.useFakeTimers();
  state.calls = 0;
  state.getMe.mockReset();
  state.setCsrfToken.mockReset();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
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
    const before = state.getMe.mock.calls.length;
    expect(before).toBe(2);
    view.unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20000);
    });
    expect(state.getMe).toHaveBeenCalledTimes(before);
  });
});

const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

describe("学生开通期间只更新本人状态", () => {
  it("短暂断网后自动恢复，从等待管理员到准备中再到可用", async () => {
    state.getMe.mockResolvedValueOnce(session("NOT_CONFIGURED"))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(session("PROVISIONING"))
      .mockResolvedValue(session("READY"));
    render(<PortalProvider><Probe /></PortalProvider>);
    await advance(0);
    await advance(10_000);
    expect(screen.getByTestId("status")).toHaveTextContent("NOT_CONFIGURED");
    await advance(10_000);
    expect(screen.getByTestId("status")).toHaveTextContent("PROVISIONING");
    await advance(5_000);
    expect(screen.getByTestId("status")).toHaveTextContent("READY");
    const calls = state.getMe.mock.calls.length;
    await advance(59_000);
    expect(state.getMe).toHaveBeenCalledTimes(calls);
    await advance(1_000);
    expect(state.getMe).toHaveBeenCalledTimes(calls + 1);
  });

  it.each([["NOT_CONFIGURED", 12, 10_000], ["PROVISIONING", 60, 5_000]] as const)(
    "%s 等待过久后每分钟只读一次，不与页面刷新叠加", async (status, attempts, interval) => {
      state.getMe.mockResolvedValue(session(status));
      render(<PortalProvider><Probe /></PortalProvider>);
      await advance(0);
      await advance(attempts * interval + 59_000);
      expect(state.getMe).toHaveBeenCalledTimes(1 + attempts);
      await advance(1_000);
      expect(state.getMe).toHaveBeenCalledTimes(2 + attempts);
    }
  );

  it("隐藏时暂停，返回时合并焦点事件，慢请求不重叠", async () => {
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    let finish!: (value: ReturnType<typeof session>) => void;
    const pending = new Promise<ReturnType<typeof session>>(resolve => { finish = resolve; });
    state.getMe.mockResolvedValueOnce(session("PROVISIONING")).mockReturnValueOnce(pending)
      .mockResolvedValue(session("READY"));
    render(<PortalProvider><Probe /></PortalProvider>);
    await advance(0);
    await advance(120_000);
    expect(state.getMe).toHaveBeenCalledTimes(1);
    visibility.mockReturnValue("visible");
    fireEvent(document, new Event("visibilitychange"));
    fireEvent.focus(window);
    await advance(60_000);
    expect(state.getMe).toHaveBeenCalledTimes(2);
    await act(async () => finish(session("READY")));
    expect(screen.getByTestId("status")).toHaveTextContent("READY");
  });

  it("磁盘就绪时通知其他组件一次，避免重复获取刚读到的身份", async () => {
    const refresh = vi.fn();
    window.addEventListener(PORTAL_REFRESH_EVENT, refresh);
    try {
      state.getMe.mockResolvedValueOnce(session("PROVISIONING")).mockResolvedValue(session("READY"));
      render(<PortalProvider><Probe /></PortalProvider>);
      await advance(0);
      await advance(5_000);
      expect(screen.getByTestId("status")).toHaveTextContent("READY");
      expect(refresh).toHaveBeenCalledTimes(1);
      expect(state.getMe).toHaveBeenCalledTimes(2);
    } finally {
      window.removeEventListener(PORTAL_REFRESH_EVENT, refresh);
    }
  });

  it("写入后的刷新未返回时，准备进度轮询不会抢先覆盖", async () => {
    let finish!: (value: ReturnType<typeof session>) => void;
    const pending = new Promise<ReturnType<typeof session>>(resolve => { finish = resolve; });
    state.getMe.mockResolvedValueOnce(session("PROVISIONING")).mockReturnValueOnce(pending)
      .mockResolvedValue(session("PROVISIONING"));
    render(<PortalProvider><Probe /></PortalProvider>);
    await advance(0);
    await act(async () => refreshPortalData());
    await advance(5_000);
    expect(state.getMe).toHaveBeenCalledTimes(2);
    await act(async () => finish(session("READY")));
    expect(screen.getByTestId("status")).toHaveTextContent("READY");
  });

  it("切换账号后不把旧页面更新为新账号的就绪状态", async () => {
    const other = session("READY");
    other.subject.coder_user_id = "other";
    state.getMe.mockResolvedValueOnce(session("PROVISIONING")).mockResolvedValue(other);
    render(<PortalProvider><Probe /></PortalProvider>);
    await advance(0);
    await advance(5_000);
    expect(screen.queryByText("READY")).toBeNull();
    expect(state.setCsrfToken.mock.calls).toEqual([["csrf"], [""]]);
    await advance(120_000);
    expect(state.getMe).toHaveBeenCalledTimes(2);
  });
});
