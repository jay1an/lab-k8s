import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import meBasic from "../fixtures/me/me-basic.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const grant = {
  id: "g1", subject_id: (meBasic as any).subject.coder_user_id, request_id: "r1",
  spec: { pool: "gpu-standard", max_spec: { cpu_millicores: 8000, memory_bytes: 8 * 1024 ** 3, gpu_standard: 2, gpu_premium: 0 }, max_uses: 1, max_concurrent: 1 },
  state: "ACTIVE", valid_from: new Date(Date.now() - 86400000).toISOString(), valid_until: new Date(Date.now() + 86400000).toISOString(),
};
const me = { ...(meBasic as any), csrf_token: "qa", grants: [grant] };
const t4 = { type_id: "tesla-t4-16gb", vendor: "NVIDIA", product_name: "Tesla T4", memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3, tier: "standard", whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, total: 4, available: 4, max_single_node: 2 };
const officialCpu = { template_slug: "lab-cpu-small", template_version_id: "v1", environment: "cpu-dev-diagnostics-r26", label: "CPU 通用", pool: "cpu", default: true, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0 };
const officialGpu = { template_slug: "lab-gpu-t4", template_version_id: "v2", environment: "gpu-t4-pytorch-r33", label: "GPU · PyTorch", pool: "gpu-standard", default: true, jupyter: true, gpu_type_ids: ["tesla-t4-16gb"], max_gpu_cards: 1 };
const personalId = "11111111-1111-4111-8111-111111111111";
const t4PersonalId = "33333333-3333-4333-8333-333333333333";
const personalCpu = { template_slug: "lab-cpu-small", template_version_id: "p1", environment: `pi-${personalId.replace(/-/g, "")}`, label: "我的 CPU 镜像", pool: "cpu", default: false, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0, kind: "personal", personal_image_id: personalId, visibility: "private" };
const personalGpu = { ...personalCpu, template_slug: "lab-gpu-t4", environment: `pi-${t4PersonalId.replace(/-/g, "")}`, label: "我的 T4 镜像", pool: "gpu-standard", gpu_type_ids: ["tesla-t4-16gb"], max_gpu_cards: 1, personal_image_id: t4PersonalId };

function installApi(overrides: Record<string, unknown> = {}) {
  state.api = {
    getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    listGPUTypes: vi.fn(async () => ({ items: [t4] })),
    listWorkspaceImages: vi.fn(async () => ({ items: [officialCpu, officialGpu, personalCpu, personalGpu] })),
    ...overrides,
  };
}
function selectOption(name: string) {
  const option = screen.getByRole("option", { name });
  fireEvent.change(option.closest("select")!, { target: { value: (option as HTMLOptionElement).value } });
}
beforeEach(() => { window.history.replaceState({}, "", "/lab/workspaces/new?pool=cpu"); installApi(); });
afterEach(cleanup);

describe("R57 创建页个人镜像", () => {
  it("试点只使用服务端核验的版本，忽略地址中的版本参数", async () => {
    const approved = "12345678-beef-42df-b123-e348d6acaa55";
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=cpu&personal_image_id=${personalId}&version=other`);
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [officialCpu, { ...personalCpu, template_version_id: approved, pin_version: true }] })) });
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", `/templates/lab-cpu-small/workspace?version=${approved}&param.personal_image_id=${personalId}`);
  });

  it("CPU 默认仍是官方环境，选择个人镜像只发送 UUID 参数", async () => {
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
    await screen.findByRole("option", { name: "我的 CPU 镜像" });
    selectOption("我的 CPU 镜像");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", `/templates/lab-cpu-small/workspace?param.personal_image_id=${personalId}`));
    expect(screen.getByRole("link", { name: "在 Coder 中创建" }).getAttribute("href")).not.toContain("param.environment");
  });

  it("个人项即使标记默认也优先官方环境", async () => {
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [officialCpu, { ...personalCpu, default: true }] })) });
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
    await screen.findByRole("option", { name: "我的 CPU 镜像" });
  });

  it("T4 个人镜像保留型号卡数并使用 UUID 参数", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    render(<App />);
    await screen.findByRole("option", { name: "我的 T4 镜像" });
    selectOption("我的 T4 镜像");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", `/templates/lab-gpu-t4/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=1&param.personal_image_id=${t4PersonalId}`));
  });

  it("个人项撤销或选项漂移后不沿用也不自动改用官方镜像", async () => {
    const images = vi.fn(async () => ({ items: [officialCpu, personalCpu] }));
    installApi({ listWorkspaceImages: images });
    render(<App />);
    await screen.findByRole("option", { name: "我的 CPU 镜像" });
    selectOption("我的 CPU 镜像");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining(`param.personal_image_id=${personalId}`)));
    images.mockResolvedValue({ items: [officialCpu] });
    act(() => { window.dispatchEvent(new Event("lab-portal:refresh")); });
    expect(await screen.findByText("该个人镜像不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    selectOption("CPU 通用");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26"));
  });
});
