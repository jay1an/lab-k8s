import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { choiceIdentity } from "../lib/workspace_catalog";
import meBasic from "../fixtures/me/me-basic.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => { resolve = resolvePromise; reject = rejectPromise; });
  return { promise, resolve, reject };
}

const grant = {
  id: "g1", subject_id: (meBasic as any).subject.coder_user_id, request_id: "r1",
  spec: { pool: "gpu-standard", max_spec: { cpu_millicores: 8000, memory_bytes: 8 * 1024 ** 3, gpu_standard: 2, gpu_premium: 0 }, max_uses: 1, max_concurrent: 1 },
  state: "ACTIVE", valid_from: new Date(Date.now() - 86400000).toISOString(), valid_until: new Date(Date.now() + 86400000).toISOString(),
};
const me = { ...(meBasic as any), csrf_token: "qa", grants: [grant] };
const meOther = {
  ...(meBasic as any), csrf_token: "qa-other",
  subject: { ...(meBasic as any).subject, coder_user_id: "22222222-2222-4222-8222-222222222222", username: "other-student", display_name: "Other Student" },
  grants: [grant],
};
const t4 = { type_id: "tesla-t4-16gb", vendor: "NVIDIA", product_name: "Tesla T4", memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3, tier: "standard", whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, total: 4, available: 4, max_single_node: 2 };
const t4Small = { ...t4, type_id: "tesla-t4-8gb", product_name: "T4 小显存", available: 4 };
const officialCpu = { template_slug: "lab-cpu-small", template_version_id: "v1", environment: "cpu-dev-diagnostics-r26", label: "CPU 通用", pool: "cpu", default: true, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0 };
const officialGpu = { template_slug: "lab-gpu-t4", template_version_id: "v2", environment: "gpu-t4-pytorch-r33", label: "GPU · PyTorch", pool: "gpu-standard", default: true, jupyter: true, gpu_type_ids: ["tesla-t4-16gb"], max_gpu_cards: 2 };
const officialGpuSmall = { template_slug: "lab-gpu-t4", template_version_id: "v3", environment: "gpu-t4-small-r33", label: "GPU · 小显存", pool: "gpu-standard", default: false, jupyter: true, gpu_type_ids: ["tesla-t4-8gb"], max_gpu_cards: 1 };
const cpuAId = "11111111-1111-4111-8111-111111111111";
const cpuBId = "22222222-2222-4222-8222-222222222222";
const gpuId = "33333333-3333-4333-8333-333333333333";
const otherCpuId = "44444444-4444-4444-8444-444444444444";
const personalCpuA = { ...officialCpu, template_version_id: "p-a", environment: `pi-${cpuAId.replace(/-/g, "")}`, label: "同名镜像", default: false, kind: "personal", personal_image_id: cpuAId, visibility: "private" };
const personalCpuB = { ...personalCpuA, template_version_id: "p-b", environment: `pi-${cpuBId.replace(/-/g, "")}`, label: "同名镜像", personal_image_id: cpuBId };
const personalCpuOther = { ...personalCpuA, template_version_id: "p-other", environment: `pi-${otherCpuId.replace(/-/g, "")}`, label: "同名镜像", personal_image_id: otherCpuId };
const personalGpu = { ...officialGpu, template_version_id: "p-gpu", environment: `pi-${gpuId.replace(/-/g, "")}`, label: "我的 T4 镜像", default: false, max_gpu_cards: 1, kind: "personal", personal_image_id: gpuId, visibility: "private" };

function readyImage(id: string, name: string, pool: "cpu" | "gpu-standard"): any {
  return {
    id, name, pool, source: "upload", status: "ready", visibility: "private", offset: 5, size_bytes: 5,
    created_at: "2026-12-22T00:00:00Z", digest: `sha256:${"a".repeat(64)}`, environment: `pi-${id.replace(/-/g, "")}`,
    allow_public: false, owner_id: me.subject.coder_user_id, owner_label: me.subject.display_name,
  };
}
function installApi(overrides: Record<string, unknown> = {}) {
  state.api = {
    getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    listEnvironments: vi.fn(async () => ({ items: [] })),
    listGPUTypes: vi.fn(async () => ({ items: [t4] })),
    listWorkspaceImages: vi.fn(async () => ({ items: [officialCpu, officialGpu, personalCpuA, personalCpuB, personalGpu] })),
    listPersonalImageCapabilities: vi.fn(async () => ({ enabled: true, chunk_bytes: 8 * 1024 * 1024, max_bytes: 8 * 1024 ** 3, registries: ["registry.example/public/"] })),
    listMyPersonalImages: vi.fn(async () => ({ items: [readyImage(cpuAId, "同名镜像", "cpu"), readyImage(cpuBId, "同名镜像", "cpu"), readyImage(gpuId, "我的 T4 镜像", "gpu-standard")] })),
    ...overrides,
  };
}
function clickCardWithId(id: string) {
  const links = screen.getAllByRole("link", { name: "创建工作区" });
  const link = links.find((candidate) => candidate.getAttribute("href")?.includes(`personal_image_id=${id}`));
  if (!link) throw new Error(`card link not found for ${id}`);
  fireEvent.click(link);
}
beforeEach(() => {
  window.history.replaceState({}, "", "/lab/environments");
  installApi();
});
afterEach(cleanup);

describe("R57-02 从我的镜像卡片进入创建页", () => {
  it("CPU 卡片点击后在目录延迟返回时仍精确选中同名不同 ID 的条目", async () => {
    const images = deferred<{ items: any[] }>();
    installApi({ listWorkspaceImages: vi.fn(() => images.promise) });
    render(<App />);
    await screen.findAllByRole("heading", { name: "同名镜像" });
    const links = screen.getAllByRole("link", { name: "创建工作区" });
    expect(links.every((link) => link.getAttribute("href")?.includes("personal_image_id="))).toBe(true);
    expect(new Set(links.map((link) => link.getAttribute("href"))).size).toBe(links.length);
    clickCardWithId(cpuBId);
    expect(await screen.findByRole("heading", { name: "创建 CPU 工作区" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    expect(screen.queryByText("该个人镜像不可用")).toBeNull();
    await act(async () => { images.resolve({ items: [officialCpu, personalCpuA, personalCpuB] }); });
    const link = await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(link).toHaveAttribute("href", `/templates/lab-cpu-small/workspace?param.personal_image_id=${cpuBId}`);
    expect(link.getAttribute("href")).not.toContain("param.environment");
    expect(screen.getByRole("combobox")).toHaveValue(choiceIdentity("lab-cpu-small", personalCpuB.environment));
  });

  it("T4 卡片点击后等待 GPU 型号加载，再精确选中个人项并保留型号卡数", async () => {
    const types = deferred<{ items: any[] }>();
    installApi({
      listGPUTypes: vi.fn(() => types.promise),
      listWorkspaceImages: vi.fn(async () => ({ items: [officialGpu, personalGpu] })),
    });
    render(<App />);
    await screen.findByRole("heading", { name: "我的 T4 镜像" });
    clickCardWithId(gpuId);
    expect(await screen.findByRole("heading", { name: "创建标准 GPU 工作区" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    await act(async () => { types.resolve({ items: [t4] }); });
    const link = await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(link).toHaveAttribute("href", `/templates/lab-gpu-t4/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=1&param.personal_image_id=${gpuId}`);
    expect(screen.getByLabelText("显卡型号")).toHaveValue("tesla-t4-16gb");
    expect(screen.getByLabelText("基础环境")).toHaveValue(choiceIdentity("lab-gpu-t4", personalGpu.environment));
  });

  it.each(["pool=cpu&pool=gpu-standard", "pool=old"])("链接资源池异常时仅允许按当前目录重新选择 %s", async query => {
    window.history.replaceState({}, "", "/lab/workspaces/new?" + query + "&personal_image_id=" + cpuAId);
    render(<App />);
    const select = await screen.findByLabelText("基础环境");
    expect(select).toHaveValue("");
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).toBeNull();
    fireEvent.change(select, { target: { value: choiceIdentity("lab-cpu-small", personalCpuB.environment) } });
    const link = await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(link).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.personal_image_id=" + cpuBId);
    const params = new URLSearchParams(location.search);
    expect(params.getAll("pool")).toEqual(["cpu"]);
    expect(params.getAll("personal_image_id")).toEqual([cpuBId]);
  });

  it("双账号旧链接不会被同名条目或官方条目替代，手动选择后才生成官方链接", async () => {
    installApi({
      getMe: vi.fn(async () => meOther),
      listWorkspaceImages: vi.fn(async () => ({ items: [officialCpu, personalCpuOther] })),
    });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=cpu&personal_image_id=${cpuBId}`);
    render(<App />);
    expect(await screen.findByText("该个人镜像不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: choiceIdentity("lab-cpu-small", "cpu-dev-diagnostics-r26") } });
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
  });

  it("刷新/返回仍按 UUID 选中；目标撤销后不自动回退官方", async () => {
    let items: any[] = [officialCpu, personalCpuB];
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items })) });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=cpu&personal_image_id=${cpuBId}`);
    const first = render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", `/templates/lab-cpu-small/workspace?param.personal_image_id=${cpuBId}`);
    first.unmount();
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", `/templates/lab-cpu-small/workspace?param.personal_image_id=${cpuBId}`);
    items = [officialCpu];
    act(() => { window.dispatchEvent(new Event("lab-portal:refresh")); });
    expect(await screen.findByText("该个人镜像不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: choiceIdentity("lab-cpu-small", "cpu-dev-diagnostics-r26") } });
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
  });

  it("切换型号后目标不可用但不会自动选用官方项", async () => {
    installApi({
      listGPUTypes: vi.fn(async () => ({ items: [t4, t4Small] })),
      listWorkspaceImages: vi.fn(async () => ({ items: [officialGpu, officialGpuSmall, personalGpu] })),
    });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=gpu-standard&personal_image_id=${gpuId}`);
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining(`param.personal_image_id=${gpuId}`));
    fireEvent.change(screen.getByLabelText("显卡型号"), { target: { value: "tesla-t4-8gb" } });
    expect(await screen.findByText("当前型号不支持该镜像")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("基础环境"), { target: { value: choiceIdentity("lab-gpu-t4", "gpu-t4-small-r33") } });
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-gpu-t4/workspace?param.gpu_type_id=tesla-t4-8gb&param.gpu_count=1&param.environment=gpu-t4-small-r33");
  });

  it("切换卡数超出个人项上限时禁用，调整卡数后恢复", async () => {
    installApi({
      listWorkspaceImages: vi.fn(async () => ({ items: [officialGpu, personalGpu] })),
    });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=gpu-standard&personal_image_id=${gpuId}`);
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining(`param.personal_image_id=${gpuId}`));
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "2" } });
    expect(await screen.findByText("当前卡数不支持该镜像")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "1" } });
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining(`param.personal_image_id=${gpuId}`));
  });

  it("目录加载失败不生成官方链接，重试后恢复目标", async () => {
    const images = vi.fn()
      .mockRejectedValueOnce(new ApiError({ status: 503, code: "UNAVAILABLE", message: "down" }))
      .mockResolvedValue({ items: [officialCpu, personalCpuB] });
    installApi({ listWorkspaceImages: images });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=cpu&personal_image_id=${cpuBId}`);
    render(<App />);
    expect(await screen.findByText("服务暂不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", `/templates/lab-cpu-small/workspace?param.personal_image_id=${cpuBId}`);
  });

  it("旧目录回退时不把个人意图改成官方模板入口", async () => {
    installApi({ listWorkspaceImages: vi.fn(async () => { throw new ApiError({ status: 404, code: "NOT_FOUND", message: "not deployed" }); }) });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=cpu&personal_image_id=${cpuBId}`);
    render(<App />);
    expect(await screen.findByText("该个人镜像不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
  });

  it("目标在目录中但账号无该池授权时禁用，不自动换官方", async () => {
    installApi({ getMe: vi.fn(async () => ({ ...me, grants: [] })) });
    window.history.replaceState({}, "", `/lab/workspaces/new?pool=gpu-standard&personal_image_id=${gpuId}`);
    render(<App />);
    expect(await screen.findByText("尚未获得该等级授权")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("基础环境")).toHaveValue(choiceIdentity("lab-gpu-t4", personalGpu.environment)));
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
  });
});
