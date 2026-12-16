import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function enter(path = "/lab/?mode=fixture&persona=basic") { window.history.replaceState(null, "", path); }
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("R45 资料与网盘入口", () => {
  it("默认公共库直达已开启，论文归档关闭；旧上传区与毕业等分类文案消失", async () => {
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "Nextcloud 网盘" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开 Nextcloud 网盘" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
    expect(within(section).getByRole("link", { name: "打开公共数据集" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/datasets");
    expect(within(section).getByRole("link", { name: "打开公共模型" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/models");
    expect(within(section).getAllByText(/点“上传资料”/)).toHaveLength(2);
    expect(section.textContent).toContain("同名冲突拒绝覆盖");
    expect(section.textContent).toContain("论文请勿放入公共库");
    expect(section.textContent).toContain("并非所有账号都可访问");
    expect(section.textContent).not.toMatch(/Library Uploads|results|毕业论文|期刊|会议|毕业/);
    expect(screen.queryByRole("link", { name: "打开论文归档" })).not.toBeInTheDocument();
    expect(screen.getAllByText(/论文归档尚未接入/).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: "公共数据集" })[0]).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/datasets");
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
  });

  it("显式关闭公共库直达时只提示在 Nextcloud 网盘内浏览有权限目录", async () => {
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "disabled");
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "Nextcloud 网盘" })).closest("section") as HTMLElement;
    expect(screen.queryByRole("link", { name: "打开公共数据集" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "打开公共模型" })).not.toBeInTheDocument();
    expect(section.textContent).toContain("公共库直达入口已关闭");
    expect(section.textContent).toContain("在 Nextcloud 网盘内");
    expect(section.textContent).toContain("有权限的目录");
    expect(section.textContent).not.toMatch(/Library Uploads|results|同名|上传资料/);
    expect(screen.getAllByRole("link", { name: "公共数据集" })[0]).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
  });

  it("双开关开启：论文按发表年份提交，不出现毕业/期刊/会议或最终归档承诺", async () => {
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "Nextcloud 网盘" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开论文归档" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_papers/");
    expect(within(section).getByText(/仅用于已发表的小论文/)).toBeInTheDocument();
    expect(within(section).getByText(/按篇提交并选择发表年份/)).toBeInTheDocument();
    expect(within(section).getByText(/学生只看本人提交，教师按年管理和确认/)).toBeInTheDocument();
    expect(section.textContent).not.toMatch(/毕业论文|期刊|会议|毕业/);
    expect(section.textContent).not.toContain("最终归档完成");
    expect(within(section).getByRole("link", { name: "打开公共数据集" })).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/apps/lab_library/datasets");
  });

  it("论文开关与公共库开关独立：公共库关闭时论文仍可开启", async () => {
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "disabled");
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    render(<App />);
    expect((await screen.findAllByRole("link", { name: /论文归档/ })).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: "打开公共数据集" })).not.toBeInTheDocument();
  });

  it("成员/管理员入口及键盘可聚焦，链接不含 token", async () => {
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    enter();
    const first = render(<App />);
    const all = await screen.findAllByRole("link", { name: /Nextcloud 网盘|公共数据集|公共模型|论文归档/ });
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

  it("网盘总开关关闭时全部隐藏，原个人盘/工作区/Coder 入口保留", async () => {
    vi.stubEnv("VITE_CLOUD_DRIVE_ENABLED", "disabled");
    enter();
    render(<App />);
    await screen.findByRole("link", { name: "个人磁盘" });
    expect(screen.queryByRole("link", { name: /Nextcloud 网盘|公共数据集|公共模型|论文归档/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Nextcloud 网盘")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /Coder 工作区/ }).length).toBeGreaterThan(0);
  });

  it("指南与开关一致：默认直达、关闭仅浏览、无数旧路径或毕业分类", async () => {
    enter("/lab/guide?mode=fixture&persona=basic");
    const first = render(<App />);
    expect(await screen.findByText(/在对应页面点“上传资料”/)).toBeInTheDocument();
    expect(screen.getByText(/同名冲突拒绝覆盖/)).toBeInTheDocument();
    expect(screen.queryByText(/Library Uploads|results|毕业论文|期刊|会议/)).not.toBeInTheDocument();
    expect(screen.getByText(/尚未接入，当前不能通过门户提交或确认/)).toBeInTheDocument();
    first.unmount();
    vi.stubEnv("VITE_CLOUD_LIBRARY_ENABLED", "disabled");
    vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", "enabled");
    render(<App />);
    expect(await screen.findByText(/直达入口已关闭；请在 Nextcloud 网盘内浏览有权限的目录/)).toBeInTheDocument();
    expect(screen.getByText(/按篇提交并选择发表年份/)).toBeInTheDocument();
    expect(screen.queryByText(/Library Uploads|results|毕业论文|期刊|会议/)).not.toBeInTheDocument();
  });
});
