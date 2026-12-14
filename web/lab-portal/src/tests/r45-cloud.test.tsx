import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function enter(path = "/lab/?mode=fixture&persona=basic") { window.history.replaceState(null, "", path); }
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("R45 资料与网盘入口", () => {
  it("默认只开放我的文件；公共库未开放不出现链接", async () => {
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "我的文件" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开我的文件" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(screen.getAllByRole("link", { name: /我的文件/ })[0]).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    for (const label of ["公共数据集", "公共模型", "论文归档"]) {
      expect(within(section).getByRole("heading", { name: label })).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: label })).not.toBeInTheDocument();
    }
    expect(within(section).getAllByText(/尚未开放/).length).toBeGreaterThanOrEqual(3);
    expect(section.textContent).not.toContain("毕业论文提交入口待后端开放");
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
  });

  it("公共库开关单独开放数据集/模型，论文仍关闭", async () => {
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "enabled");
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "我的文件" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开公共数据集" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/datasets");
    expect(within(section).getByRole("link", { name: "打开公共模型" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/models");
    expect(within(section).getAllByText(/点“上传资料”/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: "论文归档" })).not.toBeInTheDocument();
    expect(screen.getByText(/论文不进入公共库/)).toBeInTheDocument();
  });

  it("论文开关单独开放论文归档，不要求公共库", async () => {
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "我的文件" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开论文归档" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_papers/");
    expect(within(section).getByText(/毕业论文和已发表的期刊、会议等小论文/)).toBeInTheDocument();
    expect(within(section).getByText(/学生只看自己的论文，教师确认归档/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "公共数据集" })).not.toBeInTheDocument();
  });

  it("三个入口全开时成员与管理员可见；链接可键盘聚焦且不含 token", async () => {
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "enabled");
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    const first = render(<App />);
    const all = await screen.findAllByRole("link", { name: /我的文件|公共数据集|公共模型|论文归档/ });
    expect(all.length).toBeGreaterThanOrEqual(4);
    for (const link of all) expect(link.getAttribute("href")).not.toMatch(/token|user|uid/i);
    const paper = screen.getAllByRole("link", { name: /论文归档/ })[0];
    paper.focus();
    expect(document.activeElement).toBe(paper);
    first.unmount();
    enter("/lab/?mode=fixture&persona=admin");
    render(<App />);
    expect(await screen.findAllByRole("link", { name: /论文归档/ })).not.toHaveLength(0);
    expect(screen.getByRole("link", { name: "审批" })).toBeInTheDocument();
  });

  it("网盘关闭时全部隐藏，原个人盘/工作区/Coder 入口保留", async () => {
    vi.stubEnv("VITE_CLOUD_DRIVE_ENABLED", "disabled");
    enter();
    render(<App />);
    await screen.findByRole("link", { name: "个人磁盘" });
    expect(screen.queryByRole("link", { name: /我的文件|公共数据集|公共模型|论文归档/ })).not.toBeInTheDocument();
    expect(screen.queryByText("实验室网盘")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /Coder 工作区/ }).length).toBeGreaterThan(0);
  });
});
