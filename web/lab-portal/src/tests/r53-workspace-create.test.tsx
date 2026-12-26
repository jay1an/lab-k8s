import { readyRequestButton } from './readyRequestButton'
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Profiler } from "react";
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

const grant = {
  id: "g1",
  subject_id: (meBasic as any).subject.coder_user_id,
  request_id: "r1",
  spec: { pool: "gpu-standard", max_spec: { cpu_millicores: 8000, memory_bytes: 8 * 1024 ** 3, gpu_standard: 2, gpu_premium: 0 }, max_uses: 1, max_concurrent: 1 },
  state: "ACTIVE",
  valid_from: new Date(Date.now() - 86400000).toISOString(),
  valid_until: new Date(Date.now() + 86400000).toISOString(),
};
const me = { ...(meBasic as any), csrf_token: "qa", grants: [grant] };
const t4 = { type_id: "tesla-t4-16gb", vendor: "NVIDIA", product_name: "Tesla T4", memory_bytes: 16 * 1024 ** 3, visible_memory_bytes: 15 * 1024 ** 3, tier: "standard", whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, total: 4, available: 4, max_single_node: 2 };
const t4Small = { ...t4, type_id: "tesla-t4-8gb", product_name: "T4 小显存", available: 4 };
const cpuImages = [
  { template_slug: "lab-cpu-small", template_version_id: "9dac2333", environment: "cpu-dev-diagnostics-r26", label: "CPU 通用", pool: "cpu", default: true, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0 },
  { template_slug: "lab-cpu-small", template_version_id: "8b4e536d", environment: "cpu-vscode-web-v4-145-2", label: "CPU · VS Code", pool: "cpu", default: false, jupyter: false, gpu_type_ids: [], max_gpu_cards: 0 },
];
const gpuImage = { template_slug: "lab-gpu-t4", template_version_id: "c6520313", environment: "gpu-t4-pytorch-r33", label: "GPU · PyTorch", pool: "gpu-standard", default: true, jupyter: true, gpu_type_ids: ["tesla-t4-16gb"], max_gpu_cards: 2 };

function selectOption(name: string) {
  const option = screen.getByRole("option", { name });
  fireEvent.change(option.closest("select")!, { target: { value: (option as HTMLOptionElement).value } });
}

function installApi(overrides: Record<string, unknown> = {}) {
  state.api = {
    getMe: vi.fn(async () => me),
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(),
    listWorkspaceImages: vi.fn(async () => ({ items: [...cpuImages, gpuImage] })),
    listGPUTypes: vi.fn(async () => ({ items: [t4] })),
    listEnvironments: vi.fn(async () => ({ items: [] })),
    ...overrides,
  };
}

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/workspaces/new?pool=cpu");
  installApi();
});
afterEach(cleanup);

describe("R53 学生选择基础环境", () => {
  it.each([
    { from: "CPU 创建页", first: cpuImages[0], deepLink: false },
    { from: "GPU 创建页", first: gpuImage, deepLink: false },
    { from: "指定环境链接", first: cpuImages[0], deepLink: true },
  ])("从$from 进入，选项出现即改选，保留手动选择和对应的创建链接", async ({ first, deepLink }) => {
    const second = { ...first, template_slug: "lab-other", label: "另一套模板", default: false };
    const query = new URLSearchParams({ pool: first.pool });
    if (deepLink) {
      query.set("template", first.template_slug);
      query.set("environment", first.environment);
      query.set("revision", first.template_version_id);
    }
    window.history.replaceState({}, "", "/lab/workspaces/new?" + query);
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [first, second] })) });

    // 在首次能选时模拟这一帧已用完。下一个输入可在 React 的普通 effect 之前到达。
    const target = choiceIdentity(second.template_slug, second.environment);
    const now = performance.now.bind(performance);
    let elapsed = 0;
    const clock = vi.spyOn(performance, "now").mockImplementation(() => now() + elapsed);
    function onRender() {
      if (elapsed) return;
      const select = document.querySelector<HTMLSelectElement>('select[aria-label="基础环境"]');
      if (!select || select.disabled || ![...select.options].some(o => o.value === target)) return;
      elapsed = 20;
      queueMicrotask(() => fireEvent.change(select, { target: { value: target } }));
    }
    try {
      render(<Profiler id="create" onRender={onRender}><App /></Profiler>);
      await waitFor(() => {
        expect(screen.getByLabelText("基础环境")).toHaveValue(target);
        expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute(
          "href", expect.stringContaining("/templates/lab-other/workspace?"),
        );
      });
    } finally {
      clock.mockRestore();
    }
  });

  it("CPU 可独立创建并带入 Coder，不依赖 GPU 目录或授权", async () => {
    const gpuTypes = vi.fn(async () => { throw new Error("GPU 目录不应在 CPU 流程中调用"); });
    const gpuAuthz = vi.fn(async () => { throw new Error("GPU 授权不应在 CPU 流程中调用"); });
    installApi({ listGPUTypes: gpuTypes, getGpuAuthorizations: gpuAuthz });
    render(<App />);
    const link = await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(link).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
    expect(screen.getAllByRole("combobox")).toHaveLength(1);
    expect(gpuTypes).not.toHaveBeenCalled();
    expect(gpuAuthz).not.toHaveBeenCalled();
    expect(screen.getByRole("option", { name: "CPU · VS Code" })).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: choiceIdentity("lab-cpu-small", "cpu-vscode-web-v4-145-2") } });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-vscode-web-v4-145-2"));
  });

  it("同名环境的第二个 CPU 模板准确跳转，默认仍选推荐模板", async () => {
    const first = cpuImages[0]!;
    const second = { ...first, template_slug: "lab-cpu-other", template_version_id: "9914dd6c-0317-4dff-b499-7da3c4c962b9", label: "CPU 第二模板", default: false };
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [first, second] })) });
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
    await screen.findByRole("option", { name: "CPU 第二模板" });
    selectOption("CPU 第二模板");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-other/workspace?param.environment=cpu-dev-diagnostics-r26"));
  });

  it("同名环境第二个 CPU 模板的选择经过刷新仍保留", async () => {
    const first = cpuImages[0]!;
    const second = { ...first, template_slug: "lab-cpu-other", label: "CPU 第二模板", default: false };
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [first, second] })) });
    render(<App />);
    await screen.findByRole("option", { name: "CPU 第二模板" });
    selectOption("CPU 第二模板");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-cpu-other/workspace")));
    act(() => { window.dispatchEvent(new Event("lab-portal:refresh")); });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-cpu-other/workspace?param.environment=cpu-dev-diagnostics-r26"));
  });

  it("同名环境的第二个 GPU 模板带正确模板和 GPU 参数", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const second = { ...gpuImage, template_slug: "lab-gpu-other", template_version_id: "9914dd6c-0317-4dff-b499-7da3c4c962b9", label: "GPU 第二模板", default: false };
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [gpuImage, second] })) });
    render(<App />);
    await screen.findByRole("option", { name: "GPU 第二模板" });
    selectOption("GPU 第二模板");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-gpu-other/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=1&param.environment=gpu-t4-pytorch-r33"));
  });

  it("旧环境回退中同名环境的不同模板也按复合身份选择", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const optionA = { pool: "gpu-standard", template_slug: "lab-gpu-t4", gpu_type_ids: ["tesla-t4-16gb"], coder_environment_value: "gpu-t4-pytorch-r33", max_gpu_cards: 2 };
    const optionB = { ...optionA, template_slug: "lab-gpu-other" };
    const version = { environment_id: "cuda-dev", version_id: "same-version", version_label: "2026.11", status: "published", creation_options: [optionA] };
    installApi({
      listWorkspaceImages: undefined,
      listEnvironments: vi.fn(async () => ({
        items: [
          { environment_id: "cuda-dev", name: "CUDA 开发", series: "cuda-dev", versions: [version] },
          { environment_id: "cuda-dev-alt", name: "CUDA 备用", series: "cuda-dev", versions: [{ ...version, creation_options: [optionB] }] },
        ],
      })),
    });
    render(<App />);
    await screen.findByRole("option", { name: "CUDA 备用" });
    selectOption("CUDA 备用");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-gpu-other/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=1&param.environment=gpu-t4-pytorch-r33"));
  });

  it("同名环境不同模板时卡数按选中模板匹配", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const one = { ...gpuImage, template_slug: "lab-gpu-one", label: "GPU 单卡", max_gpu_cards: 1, default: true };
    const two = { ...gpuImage, template_slug: "lab-gpu-two", label: "GPU 双卡", max_gpu_cards: 2, default: false };
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [one, two] })) });
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-gpu-one/workspace"));
    await screen.findByRole("option", { name: "GPU 双卡" });
    selectOption("GPU 双卡");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-gpu-two/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=1&param.environment=gpu-t4-pytorch-r33")));
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "2" } });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates/lab-gpu-two/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=2&param.environment=gpu-t4-pytorch-r33"));
  });

  it("GPU 默认选择推荐基础环境并生成完整 Coder 参数", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    render(<App />);
    const link = await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(link).toHaveAttribute("href", "/templates/lab-gpu-t4/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=1&param.environment=gpu-t4-pytorch-r33");
    expect(screen.getByLabelText("基础环境")).toHaveValue(choiceIdentity("lab-gpu-t4", "gpu-t4-pytorch-r33"));
  });

  it("同一模板/环境的历史版本只显示一次", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    installApi({
      listWorkspaceImages: vi.fn(async () => ({
        items: [
          gpuImage,
          { ...gpuImage, template_version_id: "older", default: false },
        ],
      })),
    });
    render(<App />);
    await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(screen.getAllByRole("option", { name: "GPU · PyTorch" })).toHaveLength(1);
  });

  it("旧环境接口的两个历史版本也只显示一次", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const option = { pool: "gpu-standard", template_slug: "lab-gpu-t4", gpu_type_ids: ["tesla-t4-16gb"], coder_environment_value: "gpu-t4-pytorch-r33", max_gpu_cards: 2 };
    const version = { environment_id: "cuda-dev", version_id: "v1", version_label: "2026.10", status: "published", published_at: "2026-10-01T00:00:00Z", creation_options: [option] };
    installApi({
      listWorkspaceImages: undefined,
      listEnvironments: vi.fn(async () => ({
        items: [{ environment_id: "cuda-dev", name: "CUDA 开发", series: "cuda-dev", versions: [version, { ...version, version_id: "v2", version_label: "2026.11", published_at: "2026-11-01T00:00:00Z" }] }],
      })),
    });
    render(<App />);
    await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(screen.getAllByRole("option", { name: "CUDA 开发" })).toHaveLength(1);
    expect(screen.queryByRole("option", { name: /2026\.11/ })).not.toBeInTheDocument();
  });


  it("可在 CPU 与 GPU 之间切换，并清空不兼容选择", async () => {
    render(<App />);
    await screen.findByRole("link", { name: "在 Coder 中创建" });
    fireEvent.click(screen.getByRole("button", { name: "GPU" }));
    await waitFor(() => expect(window.location.search).toContain("pool=gpu-standard"));
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-gpu-t4/workspace"));
    fireEvent.click(screen.getByRole("button", { name: "CPU" }));
    await waitFor(() => expect(window.location.search).toContain("pool=cpu"));
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-cpu-small/workspace"));
  });

  it("新目录接口未上线时 GPU 回退旧环境目录", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const option = { pool: "gpu-standard", template_slug: "lab-gpu-t4", gpu_type_ids: ["tesla-t4-16gb"], coder_environment_value: "gpu-t4-pytorch-r33", max_gpu_cards: 2 };
    installApi({
      listWorkspaceImages: vi.fn(async () => { throw new ApiError({ status: 404, code: "NOT_FOUND", message: "not deployed" }); }),
      listEnvironments: vi.fn(async () => ({ items: [{ environment_id: "cuda-dev", name: "CUDA 开发", series: "cuda-dev", versions: [{ environment_id: "cuda-dev", version_id: "v1", version_label: "2026.11", status: "published", creation_options: [option] }] }] })),
    });
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-gpu-t4/workspace"));
  });

  it("新目录接口未上线时 CPU 保留官方模板入口，不伪造环境", async () => {
    installApi({ listWorkspaceImages: vi.fn(async () => { throw new ApiError({ status: 404, code: "NOT_FOUND", message: "not deployed" }); }) });
    render(<App />);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", "/templates");
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });

  it("凭据过期时不保留旧选项且不生成创建入口", async () => {
    installApi({ listWorkspaceImages: vi.fn(async () => { throw new ApiError({ status: 401, code: "UNAUTHENTICATED", message: "expired" }); }) });
    render(<App />);
    expect(await screen.findByText("会话已过期")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });

  it("目录无权限时保留错误信息且不生成创建入口", async () => {
    installApi({ listWorkspaceImages: vi.fn(async () => { throw new ApiError({ status: 403, code: "ACCESS_DENIED", message: "denied" }); }) });
    render(<App />);
    expect(await screen.findByText("没有权限")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
  });

  it("账号未就绪时显示阻塞原因，不生成创建入口", async () => {
    installApi({ getMe: vi.fn(async () => ({ ...me, home: { ...me.home, status: "PROVISIONING" } })) });
    render(<App />);
    expect(await screen.findByText(/个人盘正在配置/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "查看个人磁盘" })).toHaveAttribute("href", "/lab/storage");
    expect(screen.getByRole("button", { name: "在 Coder 中创建" })).toBeDisabled();
  });

  it("个人盘就绪后返回创建页，保留手选环境并重新核对账号", async () => {
    let ready = false;
    installApi({ getMe: vi.fn(async () => ready ? me : { ...me, home: { ...me.home, status: "PROVISIONING" } }) });
    render(<App />);
    const storage = await screen.findByRole("link", { name: "查看个人磁盘" });
    selectOption("CPU · VS Code");
    fireEvent.click(storage);
    const back = await screen.findByRole("link", { name: "返回创建工作区" });
    ready = true;
    fireEvent.click(back);
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href",
      expect.stringContaining("param.environment=cpu-vscode-web-v4-145-2"));
    expect(screen.queryByRole("link", { name: "查看个人磁盘" })).toBeNull();
  });

  it("暂时查不到申请时可重试，忽略其他人、其他池和已撤回的记录", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const other = { id: "existing", status: "PENDING", subject_id: me.subject.coder_user_id, pool: "gpu-standard" };
    const list = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ items: [
      { ...other, subject_id: "other" }, { ...other, pool: "gpu-premium" }, { ...other, status: "CANCELLED" },
    ] });
    installApi({ getMe: vi.fn(async () => ({ ...me, grants: [] })), listMyRequests: list });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "重试" }));
    expect(await screen.findByRole("link", { name: "申请" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "查看申请" })).toBeNull();
    expect(list).toHaveBeenCalledTimes(2);
  });

  it("授权到期后从原表单重新申请，提交后返回只显示已提交的那一份", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const record = {
      id: "requested", status: "PENDING", subject_id: me.subject.coder_user_id, pool: "gpu-standard",
      duration_seconds: 21600, created_at: new Date().toISOString(), spec: { gpu_standard: 1 },
    };
    const create = vi.fn(async () => record);
    const expired = { ...grant, state: "EXPIRED", valid_until: new Date(Date.now() - 60_000).toISOString() };
    installApi({
      getMe: vi.fn(async () => ({ ...me, grants: [expired] })), createRequest: create,
      listMyRequests: vi.fn(async () => ({ items: create.mock.calls.length ? [record] : [] })),
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "重新申请" }));
    fireEvent.change(await screen.findByLabelText(/申请用途/), { target: { value: "训练" } });
    fireEvent.click(await readyRequestButton());
    await screen.findByText("申请已提交");
    fireEvent.click(screen.getByRole("link", { name: "返回创建工作区" }));
    expect(await screen.findByRole("link", { name: "查看申请" })).toHaveAttribute("href", "/lab/requests/requested");
    expect(screen.queryByRole("link", { name: "重新申请" })).toBeNull();
    expect(create).toHaveBeenCalledTimes(1);
  });

  it("无授权时给出简短申请入口且不会假创建", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    installApi({ getMe: vi.fn(async () => ({ ...me, grants: [] })) });
    render(<App />);
    expect(await screen.findByText("尚未获得该等级授权")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "申请" })).toHaveAttribute("href", "/lab/requests/new?pool=gpu-standard");
    expect(screen.queryByText(/Policy/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "在 Coder 中创建" })).toBeDisabled();
  });

  it("创建页精简，不再显示内部口吻、固定单卡文案和三行额度", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    render(<App />);
    await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(screen.queryByText(/不会用名称猜测兼容性/)).not.toBeInTheDocument();
    expect(screen.queryByText(/整卡 1 张/)).not.toBeInTheDocument();
    expect(screen.queryByText(/本等级授权：/)).not.toBeInTheDocument();
    expect(screen.queryByText(/账号 GPU：/)).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "账号额度" })).not.toBeInTheDocument();
    expect(screen.getByText("2 张", { selector: "dd" })).toBeInTheDocument();
  });

  it("型号无卡时不可创建", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    installApi({ listGPUTypes: vi.fn(async () => ({ items: [{ ...t4, available: 0 }] })) });
    render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    expect(screen.getByRole("button", { name: "在 Coder 中创建" })).toBeDisabled();
  });

  it("刷新时两张卡变成只剩一张，不替学生改卡数，重选一张后才可创建", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const types = vi.fn(async () => ({ items: [t4] }));
    installApi({ listGPUTypes: types });
    render(<App />);
    await screen.findByRole("option", { name: "2 张" });
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "2" } });
    const link = { name: "在 Coder 中创建" };
    expect(await screen.findByRole("link", link)).toHaveAttribute("href", expect.stringContaining("gpu_count=2"));

    types.mockResolvedValue({ items: [{ ...t4, available: 1, max_single_node: 1 }] });
    fireEvent.click(screen.getByRole("button", { name: "刷新余量" }));
    await screen.findByText(/当前最多可选 1 张/);
    expect(screen.getByLabelText("整卡数量")).toHaveValue("2");
    expect(screen.getByRole("option", { name: "2 张（暂不可用）" })).toBeDisabled();
    expect(screen.queryByRole("link", link)).toBeNull();
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "1" } });
    expect(await screen.findByRole("link", link)).toHaveAttribute("href", expect.stringContaining("gpu_count=1"));
    types.mockResolvedValue({ items: [t4] });
    fireEvent.click(screen.getByRole("button", { name: "刷新余量" }));
    await screen.findByRole("option", { name: "2 张" });
    expect(screen.getByLabelText("整卡数量")).toHaveValue("1");
  });

  it.each(["占满", "下线"])("原型号%s后仍需学生亲自切换到其他显卡", async change => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const types = vi.fn(async () => ({ items: [t4, t4Small] }));
    const image = { ...gpuImage, gpu_type_ids: [t4.type_id, t4Small.type_id] };
    installApi({ listGPUTypes: types, listWorkspaceImages: vi.fn(async () => ({ items: [image] })) });
    render(<App />);
    await screen.findByRole("option", { name: "Tesla T4" });
    fireEvent.change(screen.getByLabelText("显卡型号"), { target: { value: t4.type_id } });
    const link = { name: "在 Coder 中创建" };
    expect(await screen.findByRole("link", link)).toHaveAttribute("href", expect.stringContaining(t4.type_id));
    types.mockResolvedValue({ items: change === "占满" ? [{ ...t4, available: 0 }, t4Small] : [t4Small] });
    fireEvent.click(screen.getByRole("button", { name: "刷新余量" }));
    await screen.findByText(/所选型号暂不可用/);
    expect(screen.getByLabelText("显卡型号")).toHaveValue(t4.type_id);
    expect(screen.queryByRole("link", link)).toBeNull();
    fireEvent.change(screen.getByLabelText("显卡型号"), { target: { value: t4Small.type_id } });
    expect(await screen.findByRole("link", link)).toHaveAttribute("href", expect.stringContaining(t4Small.type_id));
  });

  it("切换型号会清掉不兼容的环境并选中新环境", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const imageB = { ...gpuImage, template_version_id: "b", environment: "gpu-t4-pytorch-small", label: "GPU · 小显存", gpu_type_ids: ["tesla-t4-8gb"] };
    installApi({
      listGPUTypes: vi.fn(async () => ({ items: [t4, t4Small] })),
      listWorkspaceImages: vi.fn(async () => ({ items: [gpuImage, imageB] })),
    });
    render(<App />);
    await screen.findByRole("option", { name: /T4 小显存/ });
    fireEvent.change(screen.getByLabelText("显卡型号"), { target: { value: "tesla-t4-16gb" } });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("param.environment=gpu-t4-pytorch-r33")));
    fireEvent.change(screen.getByLabelText("显卡型号"), { target: { value: "tesla-t4-8gb" } });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("param.environment=gpu-t4-pytorch-small")));
    expect(screen.queryByRole("option", { name: "GPU · PyTorch" })).not.toBeInTheDocument();
  });

  it("切换卡数会清掉不支持该卡数的环境", async () => {
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
    const low = { ...gpuImage, environment: "gpu-t4-one-card", label: "GPU · 单卡", max_gpu_cards: 1, default: true };
    const high = { ...gpuImage, environment: "gpu-t4-two-card", label: "GPU · 双卡", max_gpu_cards: 2, default: false };
    installApi({ listWorkspaceImages: vi.fn(async () => ({ items: [low, high] })) });
    render(<App />);
    await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(screen.getByLabelText("基础环境")).toHaveValue(choiceIdentity("lab-gpu-t4", "gpu-t4-one-card"));
    fireEvent.change(screen.getByLabelText("整卡数量"), { target: { value: "2" } });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("param.gpu_count=2&param.environment=gpu-t4-two-card")));
  });

  it("目录临时失败后可重试恢复", async () => {
    const images = vi.fn()
      .mockRejectedValueOnce(new ApiError({ status: 503, code: "UNAVAILABLE", message: "down" }))
      .mockResolvedValue({ items: cpuImages });
    installApi({ listWorkspaceImages: images });
    render(<App />);
    expect(await screen.findByText("服务暂不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("lab-cpu-small"));
  });

  it("模板漂移后不自动改用新模板，重新选择后才生成新链接", async () => {
    const images = vi.fn(async () => ({ items: [{ ...cpuImages[0], template_slug: "lab-cpu-old" }, cpuImages[1]] }));
    installApi({ listWorkspaceImages: images });
    render(<App />);
    await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-cpu-old/workspace"));
    images.mockResolvedValue({ items: [{ ...cpuImages[0], template_slug: "lab-cpu-next" }, cpuImages[1]] });
    act(() => { window.dispatchEvent(new Event("lab-portal:refresh")); });
    expect(await screen.findByText("所选环境已不可用")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    selectOption("CPU 通用");
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("/templates/lab-cpu-next/workspace")));
  });
});

describe("从基础环境直接创建", () => {
  it("选择 VS Code 后保留选择和官方链接，进入页面只选中不创建",async()=>{
    window.history.replaceState({}, "", "/lab/environments");
    render(<App />);
    const entry=await screen.findByRole('link',{ name: "使用 CPU · VS Code 创建工作区" });
    fireEvent.click(entry);
    const link=await screen.findByRole("link",{name:"在 Coder 中创建"});
    expect(link.getAttribute("href")).toContain("param.environment=cpu-vscode-web-v4-145-2");
    expect(screen.getByLabelText("基础环境")).toHaveValue(choiceIdentity("lab-cpu-small","cpu-vscode-web-v4-145-2"));
  });
  it.each(["revision=old","revision=8b4e536d&personal_image_id=ambiguous","revision=8b4e536d&pool=cpu"])("过期或不明确的意图不会自动改用默认项 %s", async (revision)=>{
    window.history.replaceState({}, "", "/lab/workspaces/new?pool=cpu&template=lab-cpu-small&environment=cpu-vscode-web-v4-145-2&"+revision);
    render(<App />);
    expect(await screen.findByText(/该个人镜像不可用|所选环境已更新或下线/)).toBeInTheDocument();
    expect(screen.queryByRole("link",{name:"在 Coder 中创建"})).toBeNull();
    fireEvent.change(screen.getByLabelText("基础环境"),{target:{value:choiceIdentity("lab-cpu-small","cpu-dev-diagnostics-r26")}});
    expect(await screen.findByRole("link",{name:"在 Coder 中创建"})).toHaveAttribute("href","/templates/lab-cpu-small/workspace?param.environment=cpu-dev-diagnostics-r26");
  });
});
