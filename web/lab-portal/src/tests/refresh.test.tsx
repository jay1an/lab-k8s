import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useAsync } from "../hooks/useAsync";
import { refreshPortalData } from "../lib/refresh";

let calls = 0;
function Probe() {
  const state = useAsync(async () => {
    calls += 1;
    return calls;
  }, []);
  return (
    <div>
      <span data-testid="value">{state.data}</span>
      <button type="button" onClick={() => refreshPortalData()}>
        刷新数据
      </button>
    </div>
  );
}

describe("写操作后的全局数据失效", () => {
  it("刷新事件让挂载中的列表重新请求，不卸载表单", async () => {
    calls = 0;
    render(<Probe />);
    await waitFor(() => expect(screen.getByTestId("value").textContent).toBe("1"));
    fireEvent.click(screen.getByRole("button", { name: "刷新数据" }));
    await waitFor(() => expect(screen.getByTestId("value").textContent).toBe("2"));
    expect(calls).toBe(2);
  });
});

describe("刷新和切换账号时的数据归属", () => {
  it.each([true, false])("权限入口清除失效数据，普通列表保留历史值，clearOnError=%s", async (clearOnError) => {
    let finish!: (value: string) => void;
    const retry = new Promise<string>((resolve) => { finish = resolve; });
    const fetch = vi.fn<() => Promise<string>>()
      .mockResolvedValueOnce("old")
      .mockRejectedValueOnce(new Error("offline"))
      .mockReturnValueOnce(retry);
    const { result } = renderHook(() => useAsync(fetch, [], "owner", { clearOnError }));
    await waitFor(() => expect(result.current.data).toBe("old"));
    act(() => result.current.reload());
    await waitFor(() => expect(result.current.error).toBeInstanceOf(Error));
    expect(result.current.data).toBe(clearOnError ? null : "old");
    act(() => result.current.reload());
    expect(result.current.loading).toBe(true);
    expect(result.current.data).toBe(clearOnError ? null : "old");
    await act(async () => finish("new"));
    expect(result.current.data).toBe("new");
  });

  it("只改变账号也要重新请求，切换后的第一帧不包含旧数据", async () => {
    const frames: [string, string | null][] = [];
    const { result, rerender } = renderHook((owner: string) => {
      const state = useAsync(async () => owner, [], owner);
      frames.push([owner, state.data]);
      return state;
    }, { initialProps: "first" });
    await waitFor(() => expect(result.current.data).toBe("first"));
    rerender("second");
    await waitFor(() => expect(result.current.data).toBe("second"));
    expect(frames).not.toContainEqual(["second", "first"]);
  });
});
