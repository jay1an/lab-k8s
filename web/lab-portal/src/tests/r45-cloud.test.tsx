import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { cloudDriveConfig, cloudFilesUrl } from "../lib/cloudDrive";

const root = "https://cloud.lab.apple1ab.site/";
const entry = (path: string) => root + "apps/user_oidc/login/1?redirectUrl=" + encodeURIComponent(path);
const files = entry("/apps/files/files");
const datasets = entry("/apps/lab_library/datasets");
const models = entry("/apps/lab_library/models");
const exchange = entry("/apps/files/files?dir=" + encodeURIComponent("/我的实验文件"));

function enter(path = "/lab/?mode=fixture&persona=basic") { window.history.replaceState(null, "", path); }
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("R47 Cloud 通用入口", () => {
  it("默认公共库直达开启，只有通用 Nextcloud/公共库入口，不出现论文入口或未接入提示", async () => {
    enter();
    render(<App />);
    const section = (await screen.findByRole("heading", { name: "Nextcloud 网盘" })).closest("section") as HTMLElement;
    expect(within(section).getByRole("link", { name: "打开 Nextcloud 网盘" })).toHaveAttribute("href", files);
    expect(within(section).getByRole("link", { name: "打开公共数据集" })).toHaveAttribute("href", datasets);
    expect(within(section).getByRole("link", { name: "打开公共模型" })).toHaveAttribute("href", models);
    expect(cloudFilesUrl(cloudDriveConfig(), true)).toBe(exchange);
    for (const link of within(section).getAllByRole("link")) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }
    expect(section.textContent).not.toMatch(/点“上传资料”|同名冲突拒绝覆盖|并非所有账号都可访问/);
    expect(section.textContent).not.toMatch(/论文|lab_papers|Library Uploads|results|毕业论文|期刊|会议|尚未接入/);
    expect(section.textContent).not.toMatch(/尚未接入/);
    expect(screen.queryByRole("link", { name: /论文/ })).not.toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "公共数据集" })[0]).toHaveAttribute("href", datasets);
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
    expect(section.textContent).not.toMatch(/论文|lab_papers|尚未接入|Library Uploads|results|同名|上传资料/);
    expect(screen.getAllByRole("link", { name: "公共数据集" })[0]).toHaveAttribute("href", "https://cloud.lab.apple1ab.site/");
  });

  it("VITE_CLOUD_PAPERS_ENABLED 开、关、未设都不改变门户入口", async () => {
    for (const value of ["enabled", "disabled", undefined]) {
      cleanup();
      if (value === undefined) vi.unstubAllEnvs(); else vi.stubEnv("VITE_CLOUD_PAPERS_ENABLED", value);
      enter();
      render(<App />);
      await screen.findByRole("heading", { name: "Nextcloud 网盘" });
      expect(screen.queryByRole("link", { name: /论文/ })).not.toBeInTheDocument();
      expect(screen.queryByText(/论文归档/)).not.toBeInTheDocument();
      expect(screen.queryByText(/尚未接入/)).not.toBeInTheDocument();
      expect(screen.getAllByRole("link", { name: "打开 Nextcloud 网盘" }).length).toBeGreaterThan(0);
    }
  });

  it("成员/管理员入口及键盘可聚焦，链接不含 token/用户标识", async () => {
    enter();
    const first = render(<App />);
    const all = await screen.findAllByRole("link", { name: /Nextcloud 网盘|公共数据集|公共模型/ });
    expect(all.length).toBeGreaterThanOrEqual(6);
    for (const link of all) {
      const href = link.getAttribute("href")!;
      const url = new URL(href);
      expect(url.origin + "/").toBe(root);
      expect(url.username + url.password + url.hash).toBe("");
      expect([root, files, exchange, datasets, models]).toContain(href);
    }
    const drive = screen.getAllByRole("link", { name: /打开 Nextcloud 网盘/ })[0];
    drive.focus();
    expect(document.activeElement).toBe(drive);
    first.unmount();
    enter("/lab/?mode=fixture&persona=admin");
    render(<App />);
    expect((await screen.findAllByRole("link", { name: /Nextcloud 网盘/ })).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "审批" })).toBeInTheDocument();
  });

  it("网盘总开关关闭时全部隐藏，原个人盘/工作区/Coder 入口保留", async () => {
    vi.stubEnv("VITE_CLOUD_DRIVE_ENABLED", "disabled");
    expect(cloudFilesUrl(cloudDriveConfig(), true)).toBe("");
    enter();
    render(<App />);
    await screen.findByRole("link", { name: "个人磁盘" });
    expect(screen.queryByRole("link", { name: /Nextcloud 网盘|公共数据集|公共模型|论文/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Nextcloud 网盘")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "个人磁盘" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /我的工作区/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /Coder 工作区/ }).length).toBeGreaterThan(0);
  });

  it("其他网盘仅使用配置的 HTTPS 站点，不假定接入实验室登录服务", () => {
    vi.stubEnv("VITE_CLOUD_DRIVE_URL", "https://cloud.test/other?redirectUrl=abc#def");
    const cloud = cloudDriveConfig();
    expect(cloudFilesUrl(cloud)).toBe("https://cloud.test/apps/files/files");
    expect(cloud.modelsUrl).toBe("https://cloud.test/apps/lab_library/models");
    vi.stubEnv("VITE_CLOUD_DRIVE_URL", "http://cloud.test/");
    expect(cloudFilesUrl(cloudDriveConfig())).toBe("");
  });

  it("指南与门户都不含论文入口或未接入提示", async () => {
    enter("/lab/guide?mode=fixture&persona=basic");
    render(<App />);
    const heading = await screen.findByText("与全组共享数据集和模型");
    const shared = within(heading.closest("details") as HTMLElement);
    expect(shared.getByText("公共数据集")).toHaveAttribute("href", datasets);
    expect(shared.getByText("公共模型")).toHaveAttribute("href", models);
    expect(shared.getByText(/点“上传资料”/)).toBeInTheDocument();
    expect(screen.getByText(/同名文件不会被覆盖/)).toBeInTheDocument();
    expect(screen.queryByText(/论文|lab_papers|尚未接入|Library Uploads|results|毕业论文|期刊|会议/)).not.toBeInTheDocument();
  });
});
