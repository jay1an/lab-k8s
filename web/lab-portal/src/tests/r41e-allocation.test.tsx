import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ResourcesPage } from "../pages/ResourcesPage";
import { resourceSnapshot } from "../api/resources-fixtures";
import type { ResourceSnapshot } from "../api/resources-types";

const state = vi.hoisted(() => ({ snapshot: null as unknown as ResourceSnapshot }));
vi.mock("../hooks/useResourceSnapshot", () => ({ useResourceSnapshot: () => ({ data: state.snapshot, now: Date.now(), loading: false, error: null, refresh: vi.fn() }) }));

function card() { return screen.getByText("compute-demo-01").closest(".node-card") as HTMLElement; }
function show() { const c = card(); const button = within(c).queryByRole("button", { name: "展开逐卡详情" }); if (button) fireEvent.click(button); }

describe("GPU 逐卡分配未确认与恢复", () => {
  it("两卡未知显示未确认且型号/显存/利用率可见，单卡恢复和全恢复", () => {
    state.snapshot = resourceSnapshot("fresh", Date.now());
    const node = state.snapshot.nodes.find((n) => n.gpu_devices.length >= 2)!;
    node.gpu_devices = node.gpu_devices.map((d) => ({ ...d, allocation: "unknown" as const }));
    const { rerender } = render(<ResourcesPage />); show();
    expect(within(card()).getAllByText("未确认").length).toBeGreaterThanOrEqual(2);
    expect(within(card()).getAllByText("NVIDIA T4")[0]!).toBeInTheDocument();
    expect(within(card()).getAllByRole("progressbar").length).toBeGreaterThan(0);
    node.gpu_devices = node.gpu_devices.map((d, i) => ({ ...d, allocation: i === 0 ? "unknown" as const : "allocated" as const })); rerender(<ResourcesPage />); show();
    expect(within(card()).getByText("未确认")).toBeInTheDocument();
    expect(within(card()).getAllByText("已分配")[0]!).toBeInTheDocument();
    node.gpu_devices = node.gpu_devices.map((d) => ({ ...d, allocation: "allocated" as const })); rerender(<ResourcesPage />); show();
    expect(within(card()).queryByText("未确认")).not.toBeInTheDocument();
  });
});
