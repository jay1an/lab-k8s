import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function enter(path = "/lab/?mode=fixture&persona=basic") { window.history.replaceState(null, "", path); }
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("R45 实验室网盘入口", () => {
  it("普通成员在总览与导航找到网盘入口，并区分工作区个人盘", async () => {
    enter();
    render(<App />);
    const headings = await screen.findAllByRole("heading", { name: "实验室网盘" });
    const section = headings.map((heading) => heading.closest("section")).find(Boolean) as HTMLElement;
    const open = within(section).getByRole("link", { name: "打开实验室网盘" });
    expect(open).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(open).toHaveAttribute("target", "_blank");
    expect(within(section).getByText(/使用同一实验室账号/)).toBeInTheDocument();
    expect(within(section).getByText(/不替换工作区个人盘/)).toBeInTheDocument();
    expect(within(section).getByText(/\/datasets/)).toBeInTheDocument();
    expect(within(section).getByText(/\/models/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /实验室网盘/ })[0]).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: /上传|论文归档/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "公共资料" })).not.toBeInTheDocument();
  });

  it("管理员看到同一入口，原有管理导航保留", async () => {
    enter("/lab/?mode=fixture&persona=admin");
    render(<App />);
    expect((await screen.findAllByRole("heading", { name: "实验室网盘" })).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "打开实验室网盘" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(screen.getByRole("link", { name: "审批" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
  });

  it("配置可关闭入口，不影响原个人盘与工作区链接", async () => {
    vi.stubEnv("VITE_CLOUD_DRIVE_ENABLED", "disabled");
    enter();
    render(<App />);
    await screen.findByRole("link", { name: "个人磁盘" });
    expect(screen.queryByRole("link", { name: /实验室网盘/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
  });
});
