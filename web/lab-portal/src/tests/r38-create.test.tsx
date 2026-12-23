import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import observed from "../fixtures/r13-observed-state.json";
import { choiceIdentity } from "../lib/workspace_catalog";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const base = observed.admin_users.find((u) => u.subject.username === "r8-admin")!;
const me = { ...base, subject: { ...base.subject, is_admin: false }, csrf_token: "qa", pools: [{ id: "gpu-standard", open: true, requires_approval_for: ["basic"], max_lease_seconds: 86400 }], grants: [{ id: "g1", subject_id: base.subject.coder_user_id, request_id: "r1", spec: { pool: "gpu-standard", max_spec: { cpu_millicores: 8000, memory_bytes: 8 * 1024 ** 3, gpu_standard: 2, gpu_premium: 0 }, max_uses: 1, max_concurrent: 1 }, state: "ACTIVE", valid_from: "2026-12-01T00:00:00Z", valid_until: "2026-12-31T00:00:00Z" }], usage: { limits: { cpu_millicores: 8000, memory_bytes: 16 * 1024 ** 3 }, usage: { cpu_millicores: 1000, memory_bytes: 2 * 1024 ** 3 }, reserved: { cpu_millicores: 0, memory_bytes: 0 }, effective: { cpu_millicores: 7000, memory_bytes: 14 * 1024 ** 3 }, usage_source: "ledger" } };
const t4 = { type_id: "tesla-t4-16gb", product_name: "Tesla T4", tier: "standard", whole_card: true, schedulable: true, mixed_card_node: false, capacity_known: true, visible_memory_bytes: 15 * 1024 ** 3, memory_bytes: 16 * 1024 ** 3, total: 4, available: 2, max_single_node: 2 };
const full = { ...t4, type_id: "tesla-t4-8gb", product_name: "T4 小显存", available: 0 };
const version = { version_id: "v1", environment_id: "cuda-dev", version_label: "2026.12", status: "published", python_version: "3.13", cuda_version: "12.8", pytorch_version: "2.7", ide_version: "4.145", creation_options: [{ pool: "gpu-standard", template_slug: "lab-gpu-t4", gpu_type_ids: ["tesla-t4-16gb"], coder_environment_value: "gpu-t4-pytorch-r33", max_gpu_cards: 2 }] };
const env = { environment_id: "cuda-dev", name: "CUDA 开发", series: "cuda-dev", versions: [version] };
const legacyEnvironment = choiceIdentity("lab-gpu-t4", "gpu-t4-pytorch-r33");

beforeEach(() => {
  window.history.replaceState({}, "", "/lab/workspaces/new?pool=gpu-standard");
  state.api = { getMe: vi.fn(async () => me), setCsrfToken: vi.fn(), getMeta: vi.fn(), listGPUTypes: vi.fn(async () => ({ items: [t4, full] })), listEnvironments: vi.fn(async () => ({ items: [env, { ...env, name: "CPU-only environment", versions: [{ ...version, version_id: "cpu-v", creation_options: [] }] }] })) };
});
afterEach(cleanup);

describe("R38 GPU 创建页", () => {
  it("可用量/型号/环境联动，置灰无卡型号并生成官方 Coder 入口", async () => {
    render(<App />);
    await screen.findByRole("heading", { name: "创建标准 GPU 工作区" });
    const unavailable = await screen.findByRole("option", { name: /T4 小显存/ });
    expect((unavailable as HTMLOptionElement).disabled).toBe(true);
    expect((await screen.findByRole("option", { name: /Tesla T4/ }) as HTMLOptionElement).disabled).toBe(false);
    fireEvent.change(screen.getAllByRole("combobox")[0], { target: { value: "tesla-t4-16gb" } });
    expect(screen.queryByRole("option", { name: /CPU-only environment/ })).not.toBeInTheDocument();
    const selects = screen.getAllByRole("combobox");
    fireEvent.change(selects[1]!, { target: { value: legacyEnvironment } });
    const count = screen.getAllByRole("combobox")[2]!;
    fireEvent.change(count, { target: { value: "2" } });
    await waitFor(() => expect(screen.getByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("gpu_count=2")));
    expect(screen.getByText("7 核", { selector: "dd" })).toBeInTheDocument();
  });

  it("有效剩余为 0 时不可创建，剩余 1 时只可选 1 张", async () => {
    state.api.getGpuAuthorizations = vi.fn(async () => ({ items: [{ pool: "gpu-standard", allowed_cards: 2, used_cards: 2, remaining_cards: 0, state: "ACTIVE", valid_from: "2026-01-01T00:00:00Z", valid_until: "2026-12-31T00:00:00Z" }], account_limit_cards: 2, account_used_cards: 2, account_remaining_cards: 0 }));
    const first = render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getAllByRole("combobox")[1]!, { target: { value: legacyEnvironment } });
    expect(await screen.findByText("没有剩余卡额度")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "在 Coder 中创建" })).not.toBeInTheDocument();
    first.unmount();
    state.api.getGpuAuthorizations = vi.fn(async () => ({ items: [{ pool: "gpu-standard", allowed_cards: 2, used_cards: 1, remaining_cards: 1, state: "ACTIVE", valid_from: "2026-01-01T00:00:00Z", valid_until: "2026-12-31T00:00:00Z" }], account_limit_cards: 2, account_used_cards: 1, account_remaining_cards: 1 }));
    render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getAllByRole("combobox")[1]!, { target: { value: legacyEnvironment } });
    const link = await screen.findByRole("link", { name: "在 Coder 中创建" });
    expect(link).toHaveAttribute("href", expect.stringContaining("gpu_count=1"));
    expect(screen.getAllByRole("option", { name: /1 张/ }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("option", { name: "2 张" })).not.toBeInTheDocument();
  });

  it("两节点各余一张时单工作区只能选 1 张；单节点 4 张时可选 4 张", async () => {
    state.api.listGPUTypes = vi.fn(async () => ({ items: [{ ...t4, available: 2, max_single_node: 1 }] }));
    const first = render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getAllByRole("combobox")[1]!, { target: { value: legacyEnvironment } });
    expect(screen.queryByRole("option", { name: "2 张" })).not.toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("gpu_count=1"));
    first.unmount();
    state.api.listGPUTypes = vi.fn(async () => ({ items: [{ ...t4, available: 4, max_single_node: 4 }] }));
    state.api.listEnvironments = vi.fn(async () => ({ items: [{ ...env, versions: [{ ...version, creation_options: [{ ...version.creation_options[0]!, max_gpu_cards: 4 }] }] }] }));
    state.api.getGpuAuthorizations = vi.fn(async () => ({ items: [{ pool: "gpu-standard", allowed_cards: 4, used_cards: 0, remaining_cards: 4, state: "ACTIVE", valid_from: "2026-01-01T00:00:00Z", valid_until: "2026-12-31T00:00:00Z" }], account_limit_cards: 4, account_used_cards: 0, account_remaining_cards: 4 }));
    render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getAllByRole("combobox")[1]!, { target: { value: legacyEnvironment } });
    fireEvent.change(screen.getAllByRole("combobox")[2]!, { target: { value: "4" } });
    expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("gpu_count=4"));
  });

  it.each([null, 0])("旧模板容量缺省允许一张，显式零禁用（%s）", async (maxGpuCards) => {
    state.api.listGPUTypes.mockResolvedValue({ items: [{ ...t4, max_single_node: 2 }] });
    state.api.listEnvironments.mockResolvedValue({ items: [{ ...env, versions: [{ ...version, creation_options: [{ ...version.creation_options[0]!, max_gpu_cards: maxGpuCards }] }] }] });
    render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "tesla-t4-16gb" } });
    await screen.findByRole("option", { name: /CUDA 开发/ });
    fireEvent.change(screen.getAllByRole("combobox")[1]!, { target: { value: legacyEnvironment } });
    if (maxGpuCards === null) {
      expect(await screen.findByRole("link", { name: "在 Coder 中创建" })).toHaveAttribute("href", expect.stringContaining("gpu_count=1"));
    } else {
      expect(screen.getByRole("button", { name: "在 Coder 中创建" })).toBeDisabled();
    }
    expect(screen.queryByRole("option", { name: "2 张" })).not.toBeInTheDocument();
  });

  it("账号可用 4、授权剩余 2 时按授权限制可创建数", async () => {
    state.api.listGPUTypes = vi.fn(async () => ({ items: [{ ...t4, available: 4, max_single_node: 4 }] }));
    state.api.listEnvironments = vi.fn(async () => ({ items: [{ ...env, versions: [{ ...version, creation_options: [{ ...version.creation_options[0]!, max_gpu_cards: 4 }] }] }] }));
    state.api.getGpuAuthorizations = vi.fn(async () => ({ items: [{ pool: "gpu-standard", allowed_cards: 2, used_cards: 0, remaining_cards: 2, state: "ACTIVE", valid_from: "2026-01-01T00:00:00Z", valid_until: "2026-12-31T00:00:00Z" }], account_limit_cards: 4, account_used_cards: 0, account_remaining_cards: 4,
      pools: { "gpu-standard": { pool: "gpu-standard", direct_eligible: false, account_limit_cards: 4, account_used_cards: 0, account_reserved_cards: 0, remaining_cards: 2, request_max_cards: 2 } } }));
    render(<App />);
    await screen.findByRole("option", { name: /Tesla T4/ });
    fireEvent.change(screen.getAllByRole("combobox")[0]!, { target: { value: "tesla-t4-16gb" } });
    fireEvent.change(screen.getAllByRole("combobox")[1]!, { target: { value: legacyEnvironment } });
    expect(await screen.findByText("2 张",{ selector: "dd" })).toHaveAttribute("title", "基础 4 张 + 额外 0 张");
    expect(screen.queryByRole("option", { name: "3 张" })).not.toBeInTheDocument();
  });

  it("无授权显示申请提示但不会假创建", async () => {
    state.api.getMe.mockResolvedValue({ ...me, subject: { ...me.subject, tier: "basic" }, grants: [] });
    render(<App />);
    expect(await screen.findByText(/尚未获得该等级授权/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "在 Coder 中创建" })).toBeDisabled();
  });
});
