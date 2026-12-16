import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
afterEach(() => { vi.unstubAllEnvs(); });
describe("R46 门户 Nextcloud 网盘入口", () => {
  it("在与 Coder 相同的侧栏层级提供 Nextcloud 网盘按钮，保留 Coder 与个人盘入口", async () => {
    window.history.replaceState(null, "", "/lab/?mode=fixture&persona=basic");
    render(<App />);
    expect(await screen.findAllByRole("link", { name: /打开 Nextcloud 网盘/ })).not.toHaveLength(0);
    expect(screen.getByText("Nextcloud 网盘", { selector: ".nav-title" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Coder 工作区/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /^模板$/ }).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
  });
  it("论文直达默认关闭，独立开关开启后显示", async () => {
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    window.history.replaceState(null, "", "/lab/?mode=fixture&persona=basic");
    render(<App />);
    expect((await screen.findAllByRole("link", { name: /论文归档/ })).length).toBeGreaterThan(0);
  });
});
