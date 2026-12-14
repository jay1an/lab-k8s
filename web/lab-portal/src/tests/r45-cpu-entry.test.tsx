import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import App from "../App";

function enter(path: string) { window.history.replaceState(null, "", path); }
afterEach(cleanup);

describe("R45 CPU 首次创建入口", () => {
  it("未就绪成员的选择器 CPU 选项禁用", async () => {
    enter("/lab/requests/new?mode=fixture&persona=onboarding");
    render(<App />);
    const select = await screen.findByRole("combobox", { name: "工作区类型" });
    expect(within(select).getByRole("option", { name: "CPU 工作区" })).toBeDisabled();
  });

  it("未就绪成员直达 ?pool=cpu 显示原因，不给模板创建入口", async () => {
    enter("/lab/requests/new?pool=cpu&mode=fixture&persona=onboarding");
    render(<App />);
    expect(await screen.findByText("暂时无法创建 CPU 工作区")).toBeInTheDocument();
    const storage = screen.getByRole("link", { name: "查看个人磁盘" });
    expect(storage).toHaveAttribute("href", "/lab/storage");
    fireEvent.click(storage);
    expect((await screen.findAllByRole("heading", { name: /个人磁盘/ })).length).toBeGreaterThan(0);
    expect(window.location.pathname).toBe("/lab/storage");
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
  });

  it("就绪成员直达 ?pool=cpu 保持成功路径", async () => {
    enter("/lab/requests/new?pool=cpu&mode=fixture&persona=basic");
    render(<App />);
    expect(await screen.findByText("CPU 池无需审批")).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "前往工作区" });
    expect(links.some((link) => link.getAttribute("href") === "/lab/workspaces")).toBe(true);
  });
});
