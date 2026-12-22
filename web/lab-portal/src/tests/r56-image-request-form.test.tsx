import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import meBasic from "../fixtures/me/me-basic.json";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const me = { ...(meBasic as any), csrf_token: "qa" };
const environments = [
  { environment_id: "cpu-env", name: "CPU 通用", series: "cpu-dev", versions: [{ version_id: "v1", environment_id: "cpu-env", version_label: "2026.12", status: "published" }] },
  { environment_id: "gpu-env", name: "GPU PyTorch", series: "cuda-dev", versions: [{ version_id: "v2", environment_id: "gpu-env", version_label: "2026.12", status: "published" }] },
];

function installApi(overrides: Record<string, unknown> = {}) {
  state.api = {
    getMe: vi.fn(async () => me),
    setCsrfToken: vi.fn(),
    getMeta: vi.fn(async () => ({ service: "lab-policy", contract_version: "1.1.0", policy_version: "test", build: { commit: "test", built_at: "2026-12-22T00:00:00Z" } })),
    listEnvironments: vi.fn(async () => ({ items: environments })),
    listMyImageRequests: vi.fn(async () => ({ items: [] })),
    createImageRequest: vi.fn(async (body: any) => ({ request_id: "req-1", status: "pending", ...body })),
    cancelImageRequest: vi.fn(),
    ...overrides,
  };
}
beforeEach(() => {
  window.history.replaceState({}, "", "/lab/environments/request?environment=gpu-env");
  installApi();
});
afterEach(cleanup);

describe("R56 环境需求表单", () => {
  it("默认使用当前环境，解析包并发送真实 name/version JSON", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "申请新环境或升级" });
    await waitFor(() => expect(screen.getByLabelText(/参考基础环境/)).toHaveValue("gpu-env"));
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: "训练环境" } });
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: "numpy==1.26.4, pandas 2.0.0\nscipy" } });
    fireEvent.click(screen.getByRole("button", { name: "提交需求" }));
    await waitFor(() => expect(state.api.createImageRequest).toHaveBeenCalledTimes(1));
    const body = state.api.createImageRequest.mock.calls[0][0];
    expect(body).toMatchObject({
      purpose: "训练环境",
      base_environment: "gpu-env",
      related_environment_id: "gpu-env",
      packages: [
        { name: "numpy", version: "1.26.4" },
        { name: "pandas", version: "2.0.0" },
        { name: "scipy" },
      ],
      gpu_required: false,
      nvcc_required: false,
    });
  });

  it("无可用目录时保留原输入路径，并可提交无版本包名", async () => {
    installApi({ listEnvironments: vi.fn(async () => ({ items: [] })) });
    render(<App />);
    await screen.findByRole("heading", { name: "申请新环境或升级" });
    await waitFor(() => expect(screen.queryByRole("combobox", { name: /参考基础环境/ })).not.toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: "补充依赖" } });
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: "numpy" } });
    fireEvent.change(screen.getByLabelText(/参考基础环境/), { target: { value: "cpu-dev" } });
    fireEvent.click(screen.getByRole("button", { name: "提交需求" }));
    await waitFor(() => expect(state.api.createImageRequest).toHaveBeenCalledTimes(1));
    const body = state.api.createImageRequest.mock.calls[0][0];
    expect(body.packages).toEqual([{ name: "numpy" }]);
    expect(body.base_environment).toBe("cpu-dev");
    expect(body.related_environment_id).toBeUndefined();
    expect(screen.queryByText(/契约/)).not.toBeInTheDocument();
  });

  it("不支持的约束在软件字段行内提示且不提交", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "申请新环境或升级" });
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: "约束测试" } });
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: "numpy>=1.26.4" } });
    fireEvent.click(screen.getByRole("button", { name: "提交需求" }));
    expect(await screen.findByText(/不支持的版本约束/)).toBeInTheDocument();
    expect(state.api.createImageRequest).not.toHaveBeenCalled();
  });

  it("没有当前参数时默认选中目录首个已发布环境", async () => {
    window.history.replaceState({}, "", "/lab/environments/request");
    render(<App />);
    await screen.findByRole("heading", { name: "申请新环境或升级" });
    await waitFor(() => expect(screen.getByLabelText(/参考基础环境/)).toHaveValue("cpu-env"));
  });
});
