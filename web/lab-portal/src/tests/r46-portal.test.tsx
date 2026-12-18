import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
afterEach(() => { vi.unstubAllEnvs(); });
describe("R47 门户 Nextcloud 网盘入口", () => {
  it("在与 Coder 相同的侧栏层级提供 Nextcloud 网盘按钮，保留 Coder 与个人盘入口", async () => {
    window.history.replaceState(null, "", "/lab/?mode=fixture&persona=basic");
    render(<App />);
    expect(await screen.findAllByRole("link", { name: /打开 Nextcloud 网盘/ })).not.toHaveLength(0);
    expect(screen.getByText("Nextcloud 网盘", { selector: ".nav-title" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Coder 工作区/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /^模板$/ }).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: /论文/ })).not.toBeInTheDocument();
  });
  it("论文开关打开也不出现论文入口或未接入提示", async () => {
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    window.history.replaceState(null, "", "/lab/?mode=fixture&persona=basic");
    render(<App />);
    await screen.findByRole("heading", { name: "Nextcloud 网盘" });
    expect(screen.queryByRole("link", { name: /论文/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/论文归档|尚未接入/)).not.toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /打开 Nextcloud 网盘/ }).length).toBeGreaterThan(0);
  });
});
