import { File as NodeFile } from "node:buffer";
import { webcrypto } from "node:crypto";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import meAdmin from "../fixtures/me/me-admin.json";
import meBasic from "../fixtures/me/me-basic.json";
import { ApiError } from "../api/client";
import type { PersonalImage } from "../api/personal_images";
import { sha256Hex } from "../lib/personal_image_upload";

const state = vi.hoisted(() => ({ api: null as any }));
vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return { ...actual, createPortalApi: vi.fn(async () => state.api), readPortalEnv: () => ({ mode: "live", persona: null, scenario: "fresh" }) };
});
import App from "../App";

const memberMe = { ...(meBasic as any), csrf_token: "qa" };
const adminMe = { ...(meAdmin as any), csrf_token: "qa" };
const personalId = "11111111-1111-4111-8111-111111111111";
const capabilities = { enabled: true, chunk_bytes: 2, max_bytes: 1000, registries: ["registry.example/public/"] };

function item(overrides: Partial<PersonalImage> = {}): PersonalImage {
  return {
    id: personalId, name: "测试镜像", pool: "cpu", source: "upload", status: "uploading", visibility: "private",
    offset: 0, size_bytes: 5, created_at: "2026-12-22T00:00:00Z", digest: `sha256:${"a".repeat(64)}`,
    environment: `pi-${personalId.replace(/-/g, "")}`, allow_public: false,
    checks: [{ name: "archive", ok: true, message: "归档格式可读" }],
    ...overrides,
  };
}

function memberApi(overrides: Record<string, unknown> = {}) {
  return {
    getMe: vi.fn(async () => memberMe), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    listEnvironments: vi.fn(async () => ({ items: [] })),
    listPersonalImageCapabilities: vi.fn(async () => capabilities),
    listMyPersonalImages: vi.fn(async () => ({ items: [] })),
    ...overrides,
  };
}

function adminApi(overrides: Record<string, unknown> = {}) {
  return {
    getMe: vi.fn(async () => adminMe), setCsrfToken: vi.fn(), getMeta: vi.fn(),
    listEnvironments: vi.fn(async () => ({ items: [] })),
    listGPUTypes: vi.fn(async () => ({ items: [], tiers: {} })),
    adminListRequests: vi.fn(async () => ({ items: [], next_cursor: null })),
    listPersonalImageCapabilities: vi.fn(async () => capabilities),
    adminListPersonalImages: vi.fn(async () => ({ items: [] })),
    adminPersonalImageAction: vi.fn(async (_id: string, action: string, body: unknown) => ({ ...item(), status: action === "approve" ? "preparing" : "ready", ...(body as object) })),
    ...overrides,
  };
}

function fileOf(bytes: number[], name = "image.tar"): File {
  return new NodeFile([new Uint8Array(bytes)], name) as unknown as File;
}

async function chooseFile(label: string, file: File) {
  fireEvent.change(screen.getByLabelText(label), { target: { files: [file] } });
}

beforeEach(() => {
  vi.stubGlobal("crypto", webcrypto);
  window.history.replaceState({}, "", "/lab/environments");
  state.api = memberApi();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("R57 我的镜像", () => {
  it("暂停接收新上传时，已就绪的私有镜像仍可创建工作区", async () => {
    state.api = memberApi({
      listPersonalImageCapabilities: vi.fn(async () => ({ ...capabilities, upload_enabled: false })),
      listMyPersonalImages: vi.fn(async () => ({ items: [item({ status: "ready" })] })),
    });
    render(<App />);
    expect(await screen.findByRole("link", { name: "创建工作区" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "导入镜像" })).not.toBeInTheDocument();
  });

  it("CPU 私有试点只提供已开通的导入选项", async () => {
    state.api = memberApi({
      listPersonalImageCapabilities: vi.fn(async () => ({ ...capabilities, private_only: true, cpu_only: true, registries: [] })),
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "导入镜像" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("CPU")).toBeInTheDocument();
    expect(dialog.queryByRole("combobox")).not.toBeInTheDocument();
    expect(dialog.queryByRole("option", { name: "标准 GPU" })).not.toBeInTheDocument();
    expect(dialog.queryByLabelText(/允许管理员公开/)).not.toBeInTheDocument();
  });

  it("仅有审核权限的管理员能查看准备状态，不会重复审批或公开试点镜像", async () => {
    window.history.replaceState({}, "", "/lab/admin/approvals");
    state.api = adminApi({
      listPersonalImageCapabilities: vi.fn(async () => ({ ...capabilities, enabled: false, review_enabled: true, private_only: true })),
      adminListPersonalImages: vi.fn(async () => ({ items: [
        item({ status: "preparing" }),
        item({ id: "8fd77a16-833f-4a90-817c-b746d9bfe799", name: "已就绪的镜像", status: "ready", allow_public: true }),
      ] })),
    });
    render(<App />);
    expect(await screen.findByText("节点准备中")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "公开" })).not.toBeInTheDocument();
  });

  it("capabilities 关闭时不显示新入口，原环境页保留", async () => {
    state.api = memberApi({ listPersonalImageCapabilities: vi.fn(async () => ({ ...capabilities, enabled: false })) });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "环境目录" })).toBeInTheDocument();
    expect(screen.queryByText("我的镜像")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "导入镜像" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "申请新环境" })).toBeInTheDocument();
  });

  it("capabilities 404 时同样隐藏新入口", async () => {
    state.api = memberApi({ listPersonalImageCapabilities: vi.fn(async () => { throw new ApiError({ status: 404, code: "NOT_FOUND", message: "not deployed" }); }) });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "环境目录" })).toBeInTheDocument();
    expect(screen.queryByText("我的镜像")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "导入镜像" })).not.toBeInTheDocument();
  });

  it("未知状态不提供创建入口", async () => {
    state.api = memberApi({
      listMyPersonalImages: vi.fn(async () => ({ items: [item({ status: "next-generation", offset: 5, size_bytes: 5 })] })),
    });
    render(<App />);
    expect(await screen.findByText("状态待确认")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
  });

  it("可用项的创建工作区链接携带 personal_image_id", async () => {
    state.api = memberApi({
      listMyPersonalImages: vi.fn(async () => ({ items: [item({ status: "ready", offset: 5, size_bytes: 5 })] })),
    });
    render(<App />);
    const card = (await screen.findByRole("heading", { name: "测试镜像" })).closest("article")!;
    expect(within(card).getByRole("link", { name: "创建工作区" })).toHaveAttribute("href", `/lab/workspaces/new?pool=cpu&personal_image_id=${personalId}`);
  });

  it("检查中、失败和被拒绝时显示明确下一步", async () => {
    state.api = memberApi({
      retryPersonalImage: vi.fn(),
      revokePersonalImage: vi.fn(),
      listMyPersonalImages: vi.fn(async () => ({ items: [
        item({ id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", name: "检查中的镜像", status: "checking", offset: 5, size_bytes: 5 }),
        item({ id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", name: "失败的镜像", status: "failed", reason: "镜像检查未通过" }),
        item({ id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", name: "被拒绝的镜像", status: "rejected", reason: "镜像内容不符合要求" }),
      ] })),
    });
    render(<App />);
    const checkingCard = (await screen.findByRole("heading", { name: "检查中的镜像" })).closest("article")!;
    const failedCard = screen.getByRole("heading", { name: "失败的镜像" }).closest("article")!;
    const rejectedCard = screen.getByRole("heading", { name: "被拒绝的镜像" }).closest("article")!;
    expect(within(checkingCard).getByText("正在自动检查，结果会自动更新。")).toBeInTheDocument();
    expect(within(failedCard).getByText("可重试；如仍失败，请重新导入。")).toBeInTheDocument();
    expect(within(failedCard).getByRole("button", { name: "重试" })).toBeInTheDocument();
    expect(within(rejectedCard).getByText("请根据原因修改镜像后重新导入。")).toBeInTheDocument();
    expect(within(rejectedCard).getByRole("button", { name: "重新导入" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
  });

  it("上传文件逐块校验，完成后只进入自动检查且不能立即创建", async () => {
    let current: PersonalImage | null = null;
    let listItems: PersonalImage[] = [];
    const upload = vi.fn(async (_id: string, offset: number, chunk: Blob) => {
      current = { ...current!, offset: offset + chunk.size };
      return { offset: current.offset };
    });
    state.api = memberApi({
      listMyPersonalImages: vi.fn(async () => ({ items: listItems })),
      createPersonalImage: vi.fn(async (body: any) => {
        current = item({ name: body.name, pool: body.pool, size_bytes: body.size_bytes, offset: 0, status: "uploading", chunk_hashes: [] });
        return current;
      }),
      getPersonalImage: vi.fn(async () => ({ ...current!, chunk_hashes: current!.chunk_hashes ?? [] })),
      uploadPersonalImageChunk: upload,
      completePersonalImage: vi.fn(async () => {
        current = { ...current!, status: "checking", offset: 5, digest: `sha256:${"b".repeat(64)}` };
        listItems = [current];
        return current;
      }),
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "导入镜像" }));
    fireEvent.change(screen.getByLabelText(/镜像名称/), { target: { value: "我的新镜像" } });
    await chooseFile("选择镜像文件", fileOf([1, 2, 3, 4, 5]));
    const start = screen.getByRole("button", { name: "开始导入" });
    fireEvent.click(start);
    fireEvent.click(start);
    await waitFor(() => expect(state.api.completePersonalImage).toHaveBeenCalledTimes(1));
    expect(upload.mock.calls.map((call) => call[1])).toEqual([0, 2, 4]);
    expect(state.api.createPersonalImage).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/已上传，正在自动检查/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("dialog")).getAllByRole("button", { name: "关闭" }).at(-1)!);
    expect(await screen.findByText("自动检查中")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
  });

  it("刷新后重选错文件拒绝续传，选回原文件才继续", async () => {
    const original = fileOf([1, 2, 3, 4, 5]);
    const hashes = [await sha256Hex(await original.slice(0, 2).arrayBuffer()), await sha256Hex(await original.slice(2, 4).arrayBuffer())];
    let listItems: PersonalImage[] = [item({ offset: 4, size_bytes: 5, status: "uploading" })];
    const upload = vi.fn(async (_id: string, offset: number, chunk: Blob) => ({ offset: offset + chunk.size }));
    state.api = memberApi({
      listMyPersonalImages: vi.fn(async () => ({ items: listItems })),
      getPersonalImage: vi.fn(async () => ({ ...listItems[0]!, chunk_hashes: hashes })),
      uploadPersonalImageChunk: upload,
      completePersonalImage: vi.fn(async () => {
        const done = { ...listItems[0]!, status: "checking", offset: 5 };
        listItems = [done];
        return done;
      }),
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "继续上传" }));
    await chooseFile("选择镜像文件", fileOf([9, 2, 3, 4, 5]));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "继续上传" }));
    expect(await screen.findByText(/不一致/)).toBeInTheDocument();
    expect(upload).not.toHaveBeenCalled();
    await chooseFile("选择镜像文件", original);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "重试" }));
    await waitFor(() => expect(state.api.completePersonalImage).toHaveBeenCalledTimes(1));
    expect(upload).toHaveBeenCalledTimes(1);
    expect(upload.mock.calls[0]![1]).toBe(4);
  });

  it("仓库来源只创建并轮询，不额外 complete", async () => {
    let listItems: PersonalImage[] = [];
    const created = item({ name: "仓库镜像", source: "registry", status: "checking", offset: 0, size_bytes: null, reference: "registry.example/public/team/image:1", allow_public: false, digest: `sha256:${"f".repeat(64)}` });
    const create = vi.fn(async (_body: any) => { listItems = [created]; return created; });
    const complete = vi.fn();
    const get = vi.fn();
    state.api = memberApi({
      listMyPersonalImages: vi.fn(async () => ({ items: listItems })),
      createPersonalImage: create,
      completePersonalImage: complete,
      getPersonalImage: get,
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "导入镜像" }));
    fireEvent.change(screen.getByLabelText(/镜像名称/), { target: { value: "仓库镜像" } });
    fireEvent.change(screen.getByLabelText(/来源/), { target: { value: "registry" } });
    fireEvent.change(screen.getByLabelText(/仓库引用/), { target: { value: "registry.example/public/team/image:1" } });
    expect(screen.getByLabelText(/允许管理员公开/)).not.toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "开始导入" }));
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create.mock.calls[0]![0]).toMatchObject({ name: "仓库镜像", pool: "cpu", source: "registry", reference: "registry.example/public/team/image:1", allow_public: false });
    expect(await screen.findByText(/已提交，正在自动检查/)).toBeInTheDocument();
    expect((await screen.findAllByText("自动检查中")).length).toBeGreaterThan(0);
    expect(complete).not.toHaveBeenCalled();
    expect(get).not.toHaveBeenCalled();
    expect(screen.queryByRole("link", { name: "创建工作区" })).not.toBeInTheDocument();
  });

  it("取消上传会中止并撤销当前上传项，不调用 complete", async () => {
    let current: PersonalImage | null = null;
    const upload = vi.fn((_id: string, _offset: number, _chunk: Blob, _sha: string, _key: string, signal?: AbortSignal) => new Promise<{ offset: number }>((_resolve, reject) => {
      signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
    }));
    state.api = memberApi({
      createPersonalImage: vi.fn(async (body: any) => {
        current = item({ name: body.name, size_bytes: body.size_bytes, offset: 0, status: "uploading", chunk_hashes: [] });
        return current;
      }),
      getPersonalImage: vi.fn(async () => ({ ...current!, chunk_hashes: [] })),
      uploadPersonalImageChunk: upload,
      completePersonalImage: vi.fn(),
      revokePersonalImage: vi.fn(async () => {
        current = { ...current!, status: "revoked", reason: "本人撤销" };
        return current;
      }),
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "导入镜像" }));
    fireEvent.change(screen.getByLabelText(/镜像名称/), { target: { value: "取消的镜像" } });
    await chooseFile("选择镜像文件", fileOf([1, 2, 3, 4, 5]));
    fireEvent.click(screen.getByRole("button", { name: "开始导入" }));
    fireEvent.click(await screen.findByRole("button", { name: "取消上传" }));
    await waitFor(() => expect(state.api.revokePersonalImage).toHaveBeenCalledTimes(1));
    expect(state.api.revokePersonalImage).toHaveBeenCalledWith(personalId, expect.any(String), "uploading");
    expect(state.api.completePersonalImage).not.toHaveBeenCalled();
    expect(await screen.findByText("已取消。")).toBeInTheDocument();
  });

  it("轮询在组件卸载时清理", async () => {
    state.api = memberApi({
      listMyPersonalImages: vi.fn(async () => ({ items: [item({ status: "pending", offset: 5, size_bytes: 5 })] })),
    });
    const setIntervalSpy = vi.spyOn(window, "setInterval").mockReturnValue(4242 as unknown as ReturnType<typeof window.setInterval>);
    const clearIntervalSpy = vi.spyOn(window, "clearInterval");
    const view = render(<App />);
    expect(await screen.findByText("待审核")).toBeInTheDocument();
    expect(setIntervalSpy).toHaveBeenCalled();
    state.api.listMyPersonalImages = vi.fn(async () => ({ items: [item({ status: "ready", offset: 5, size_bytes: 5 })] }));
    act(() => { window.dispatchEvent(new Event("lab-portal:refresh")); });
    expect(await screen.findByRole("link", { name: "创建工作区" })).toBeInTheDocument();
    expect(clearIntervalSpy).toHaveBeenCalledWith(4242);
    view.unmount();
  });
});

describe("R57 管理员个人镜像审核", () => {
  const pending = item({ name: "待审镜像", status: "pending", owner_id: "owner-a", owner_label: "成员甲", offset: 5, size_bytes: 5, allow_public: true, digest: `sha256:${"c".repeat(64)}` });
  const ready = item({ id: "22222222-2222-4222-8222-222222222222", name: "可公开镜像", status: "ready", owner_id: "owner-b", owner_label: "成员乙", offset: 0, size_bytes: null, allow_public: true, digest: `sha256:${"d".repeat(64)}` });
  const noConsent = item({ id: "33333333-3333-4333-8333-333333333333", name: "未同意公开镜像", status: "ready", owner_id: "owner-a", owner_label: "成员甲", offset: 0, size_bytes: null, allow_public: false, digest: `sha256:${"e".repeat(64)}` });

  it("展示所有人、来源、检查与完整摘要，审批与公开分开", async () => {
    state.api = adminApi({
      adminListPersonalImages: vi.fn(async () => ({ items: [pending, ready, noConsent] })),
    });
    window.history.replaceState({}, "", "/lab/admin/approvals");
    render(<App />);
    expect(await screen.findByText("个人镜像审核")).toBeInTheDocument();
    expect((await screen.findAllByText(/成员甲/)).length).toBeGreaterThan(0);
    expect((await screen.findAllByText(/成员乙/)).length).toBeGreaterThan(0);
    const pendingCard = (await screen.findByRole("heading", { name: "待审镜像" })).closest("article")!;
    expect(within(pendingCard).getByText(pending.digest!)).toBeInTheDocument();
    expect(within(pendingCard).getByText(/归档格式可读/)).toBeInTheDocument();
    const noConsentCard = screen.getByRole("heading", { name: "未同意公开镜像" }).closest("article")!;
    expect(within(noConsentCard).getByText("上传者未同意公开，不能公开。")).toBeInTheDocument();
    expect(within(noConsentCard).queryByRole("button", { name: "公开" })).not.toBeInTheDocument();
    fireEvent.click(within(pendingCard).getByRole("button", { name: "批准" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "批准" }));
    await waitFor(() => expect(state.api.adminPersonalImageAction).toHaveBeenCalledWith(pending.id, "approve", { digest: pending.digest, reason: "" }, expect.any(String)));
    expect(state.api.adminPersonalImageAction).not.toHaveBeenCalledWith(pending.id, "publish", expect.anything(), expect.anything());
  });

  it("拒绝必须填写可读原因", async () => {
    state.api = adminApi({ adminListPersonalImages: vi.fn(async () => ({ items: [pending] })) });
    window.history.replaceState({}, "", "/lab/admin/approvals");
    render(<App />);
    const card = (await screen.findByRole("heading", { name: "待审镜像" })).closest("article")!;
    fireEvent.click(within(card).getByRole("button", { name: "拒绝" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "拒绝" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/原因/), { target: { value: "镜像内容不符合要求" } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    await waitFor(() => expect(state.api.adminPersonalImageAction).toHaveBeenCalledWith(pending.id, "reject", { digest: pending.digest, reason: "镜像内容不符合要求" }, expect.any(String)));
  });

  it("公开与撤销都先确认范围；撤销必须填写原因", async () => {
    state.api = adminApi({
      adminListPersonalImages: vi.fn(async () => ({ items: [ready] })),
    });
    window.history.replaceState({}, "", "/lab/admin/approvals");
    render(<App />);
    const readyCard = (await screen.findByRole("heading", { name: "可公开镜像" })).closest("article")!;
    fireEvent.click(within(readyCard).getByRole("button", { name: "公开" }));
    let dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("所有成员");
    fireEvent.click(within(dialog).getByRole("button", { name: "确认公开" }));
    await waitFor(() => expect(state.api.adminPersonalImageAction).toHaveBeenCalledWith(ready.id, "publish", { digest: ready.digest, reason: "" }, expect.any(String)));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const readyCardAgain = (await screen.findByRole("heading", { name: "可公开镜像" })).closest("article")!;
    fireEvent.click(within(readyCardAgain).getByRole("button", { name: "撤销" }));
    dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("正在运行的工作区不会自动停止");
    const confirm = within(dialog).getByRole("button", { name: "确认撤销" });
    expect(confirm).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/原因/), { target: { value: "内容不再使用" } });
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);
    await waitFor(() => expect(state.api.adminPersonalImageAction).toHaveBeenCalledWith(ready.id, "revoke", { digest: ready.digest, reason: "内容不再使用" }, expect.any(String)));
  });
});

it("撤销已就绪的镜像必须明确确认，返回保留原镜像", async () => {
  const revokePersonalImage = vi.fn(async () => item({ status: "revoked" }));
  state.api = memberApi({
    listPersonalImageCapabilities: vi.fn(async () => ({ ...capabilities, upload_enabled: false })),
    listMyPersonalImages: vi.fn(async () => ({ items: [item({ status: "ready" })] })),
    revokePersonalImage,
  });
  render(<App />);
  const button=await screen.findByRole("button",{name:"撤销"});
  fireEvent.click(button);
  const dialog=screen.getByRole("dialog",{name:"撤销个人镜像"});
  expect(dialog.textContent).toContain(item().name);
  expect(dialog.textContent).toContain("未开放重新导入");
  fireEvent.click(within(dialog).getByRole("button",{name:"返回"}));
  expect(revokePersonalImage).not.toHaveBeenCalled();
  fireEvent.click(button);
  fireEvent.click(screen.getByRole("button",{name:"确认撤销"}));
  await waitFor(()=>expect(revokePersonalImage).toHaveBeenCalledTimes(1));
});

it("公开过的镜像不重复公开，列表变化后不能继续确认旧镜像",async()=>{
  const image=item({ name:"共享练习镜像", status:"ready", visibility:"public", allow_public:true });
  let status="ready";
  state.api=adminApi({adminListPersonalImages:vi.fn(async()=>({items:[{...image,status}]}))});
  window.history.replaceState({},"","/lab/admin/approvals");
  render(<App/>);
  const card=(await screen.findByRole("heading",{name:image.name})).closest("article")!;
  expect(within(card).queryByRole("button",{name:"公开"})).not.toBeInTheDocument();
  fireEvent.click(within(card).getByRole("button",{name:"撤销"}));
  const dialog=within(screen.getByRole("dialog"));
  fireEvent.change(dialog.getByLabelText(/原因/),{target:{value:"停止提供"}});
  const confirm=dialog.getByRole("button",{name:"确认撤销"});
  expect(confirm).toBeEnabled();
  status="revoked";
  fireEvent(window,new Event("lab-portal:refresh"));
  await dialog.findByText("镜像状态已变化");
  expect(confirm).toBeDisabled();
  expect(state.api.adminPersonalImageAction).not.toHaveBeenCalled();
});
