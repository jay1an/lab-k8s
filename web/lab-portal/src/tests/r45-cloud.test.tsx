import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function enter(path = "/lab/?mode=fixture&persona=basic") { window.history.replaceState(null, "", path); }
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("R45 资料与网盘入口", () => {
  it("默认：我的文件可用，公共库旧址指引完整，不出现开发说明", async () => {
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "我的文件" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开我的文件" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(within(section).getAllByRole("link", { name: "到我的文件浏览" })).toHaveLength(2);
    for (const path of ["Library Uploads/datasets", "Library Uploads/models", "Library Uploads/results", "datasets", "models"]) {
      expect(section.textContent).toContain(path);
    }
    expect(section.textContent).toContain("上传即公开共享，论文请勿放入");
    expect(section.textContent).toContain("目录内上传页尚未切换");
    expect(section.textContent).not.toContain("不提供死链");
    expect(section.textContent).not.toContain("无需再次登录");
    expect(screen.queryByRole("link", { name: "打开公共数据集" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "打开公共模型" })).not.toBeInTheDocument();
    const navDataset = screen.getAllByRole("link", { name: /公共数据集/ })[0];
    expect(navDataset).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(screen.queryByRole("link", { name: /论文归档/ })).not.toBeInTheDocument();
    expect(screen.getAllByText(/论文归档尚未接入/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/门户不猜测|不提供死链/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
  });

  it("公共库开关开启后只介绍目录内上传，不再指引旧 Library Uploads", async () => {
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "enabled");
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "我的文件" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开公共数据集" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/datasets");
    expect(within(section).getByRole("link", { name: "打开公共模型" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/models");
    expect(within(section).getAllByText(/点“上传资料”/)).toHaveLength(2);
    expect(section.textContent).not.toContain("Library Uploads");
    expect(within(section).queryByText(/已发表/)).not.toBeInTheDocument();
  });

  it("论文开关独立；开启后按篇提交并保留公共库关闭指引", async () => {
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "我的文件" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开论文归档" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_papers/");
    expect(within(section).getByText(/毕业论文和已发表的期刊、会议等小论文/)).toBeInTheDocument();
    expect(within(section).getByText(/学生只看自己的论文，教师确认归档/)).toBeInTheDocument();
    expect(section.textContent).toContain("Library Uploads/datasets");
  });

  it("三个入口全开时成员/管理员可见；键盘可聚焦且不含 token", async () => {
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "enabled");
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    const first = render(<App />);
    const all = await screen.findAllByRole("link", { name: /我的文件|公共数据集|公共模型|论文归档/ });
    expect(all.length).toBeGreaterThanOrEqual(7);
    for (const link of all) expect(link.getAttribute("href")).not.toMatch(/token|user|uid/i);
    const paper = screen.getAllByRole("link", { name: /论文归档/ })[0];
    paper.focus();
    expect(document.activeElement).toBe(paper);
    first.unmount();
    enter("/lab/?mode=fixture&persona=admin");
    render(<App />);
    expect((await screen.findAllByRole("link", { name: /论文归档/ })).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "审批" })).toBeInTheDocument();
  });

  it("网盘关闭时全部隐藏，原个人盘/工作区/Coder 入口保留", async () => {
    vi.stubEnv("VITE_CLOUD_DRIVE_ENABLED", "disabled");
    enter();
    render(<App />);
    await screen.findByRole("link", { name: "个人磁盘" });
    expect(screen.queryByRole("link", { name: /我的文件|公共数据集|公共模型|论文归档/ })).not.toBeInTheDocument();
    expect(screen.queryByText("资料与网盘")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /Coder 工作区/ }).length).toBeGreaterThan(0);
  });

  it("指南按新旧开关给出对应指引，不含实现说明", async () => {
    enter("/lab/guide?mode=fixture&persona=basic");
    const first = render(<App />);
    expect(await screen.findByText(/Library Uploads\/datasets/)).toBeInTheDocument();
    expect(screen.getByText(/回执在/)).toBeInTheDocument();
    expect(screen.getByText(/尚未接入，当前不能通过门户提交/)).toBeInTheDocument();
    expect(screen.queryByText(/不转发 token|不猜测 Nextcloud/)).not.toBeInTheDocument();
    first.unmount();
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "enabled");
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    render(<App />);
    expect(await screen.findByText(/在对应页面点“上传资料”/)).toBeInTheDocument();
    expect(screen.queryByText(/Library Uploads/)).not.toBeInTheDocument();
    expect(screen.getByText(/可按篇提交/)).toBeInTheDocument();
  });
});
