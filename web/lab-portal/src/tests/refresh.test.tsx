import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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
