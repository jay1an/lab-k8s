import { describe, expect, it } from "vitest";
import { reconcileSelection, selectEnvironment } from "../lib/workspace_selection";
import { buildWorkspaceUrl, choiceIdentity, dedupeWorkspaceImages, legacyChoices, workspaceImageChoices, type WorkspaceChoice } from "../lib/workspace_catalog";

const base: WorkspaceChoice = {
  key: choiceIdentity("lab-gpu-t4", "gpu-t4-pytorch-r33"),
  value: choiceIdentity("lab-gpu-t4", "gpu-t4-pytorch-r33"),
  kind: "official",
  pool: "gpu-standard",
  templateSlug: "lab-gpu-t4",
  environment: "gpu-t4-pytorch-r33",
  label: "GPU · PyTorch",
  gpuTypeIds: ["tesla-t4-16gb"],
  maxGpuCards: 2,
  default: true,
  jupyter: true,
};

describe("环境选择与刷新", () => {
  const other = { ...base, value: "other" };
  const personal = { ...base, value: "personal", kind: "personal" as const };

  it("优先选唯一的官方推荐项，有多个推荐时留给学生选", () => {
    const empty = selectEnvironment();
    expect(reconcileSelection(empty, [personal, base], false)).toEqual(selectEnvironment(base.value));
    expect(reconcileSelection(empty, [base, other], false)).toEqual(empty);
    expect(reconcileSelection(empty, [personal], false)).toEqual(selectEnvironment(personal.value));
  });

  it("同一硬件刷新时不换掉手选项，即使消失的模板稍后又回来也要确认", () => {
    const manual = selectEnvironment(other.value);
    expect(reconcileSelection(manual, [base, { ...other, default: false }], false)).toEqual(manual);
    const removed = reconcileSelection(manual, [base], false);
    expect(removed).toEqual({ value: "", problem: "unavailable" });
    expect(reconcileSelection(removed, [other], false)).toEqual(removed);
    expect(reconcileSelection(removed, [base], true)).toEqual(selectEnvironment(base.value));
  });
});

describe("R53 workspace catalog", () => {
  it("生成 Coder 已有创建链接并对参数和模板路径编码", () => {
    expect(buildWorkspaceUrl({ ...base, templateSlug: "lab gpu/x", environment: "gpu env &/?", gpuTypeIds: ["t4 / 16"] }, "t4 / 16", 2))
      .toBe("/templates/lab%20gpu%2Fx/workspace?param.gpu_type_id=t4%20%2F%2016&param.gpu_count=2&param.environment=gpu%20env%20%26%2F%3F");
    expect(buildWorkspaceUrl({ ...base, pool: "cpu", templateSlug: "lab-cpu-small", environment: "cpu dev", gpuTypeIds: [], maxGpuCards: 0 }, "", 1))
      .toBe("/templates/lab-cpu-small/workspace?param.environment=cpu%20dev");
  });

  it("同模板/环境的重复项优先保留服务端默认项", () => {
    const item = { template_slug: "lab-gpu-t4", template_version_id: "v1", environment: "gpu-t4-pytorch-r33", label: "GPU · PyTorch", pool: "gpu-standard" as const, default: false, jupyter: true, gpu_type_ids: ["tesla-t4-16gb"], max_gpu_cards: 2 };
    expect(dedupeWorkspaceImages([item, { ...item, template_version_id: "v2", default: true }])).toEqual([{ ...item, template_version_id: "v2", default: true }]);
  });

  it("旧环境目录中同环境历史版本去重并保留最新发布版本", () => {
    const option = { pool: "gpu-standard", template_slug: "lab-gpu-t4", gpu_type_ids: ["tesla-t4-16gb"], coder_environment_value: "gpu-t4-pytorch-r33", max_gpu_cards: 2 };
    const version = { environment_id: "cuda-dev", version_id: "v1", version_label: "2026.10", status: "published" as const, published_at: "2026-10-01T00:00:00Z", creation_options: [option] };
    const choices = legacyChoices([{ environment_id: "cuda-dev", name: "CUDA 开发", series: "cuda-dev", versions: [version, { ...version, version_id: "v2", published_at: "2026-11-01T00:00:00Z" }] } as any], "gpu-standard", "tesla-t4-16gb");
    expect(choices).toHaveLength(1);
    expect(choices[0]).toMatchObject({ value: choiceIdentity("lab-gpu-t4", "gpu-t4-pytorch-r33"), environment: "gpu-t4-pytorch-r33", maxGpuCards: 2 });
  });

  it("CPU 的空型号数组可进入目录，异常 null 条目不进入可创建目录", () => {
    const cpu = { template_slug: "lab-cpu-small", template_version_id: "v1", environment: "cpu-dev-diagnostics-r26", label: "CPU 通用", pool: "cpu" as const, default: true, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0 };
    const bad = { ...cpu, template_version_id: "bad", environment: "cpu-null", label: "CPU 异常", gpu_type_ids: null as unknown as string[] };
    const personal = { ...cpu, template_version_id: "p1", environment: "pi-1111", label: "我的 CPU 镜像", kind: "personal" as const, personal_image_id: "11111111-1111-4111-8111-111111111111" };
    const choices = workspaceImageChoices([cpu, bad, personal], "cpu", "");
    expect(choices.map((choice) => choice.label)).toEqual(["CPU 通用", "我的 CPU 镜像"]);
    expect(choices.some((choice) => choice.label === "CPU 异常")).toBe(false);
  });

  it("相同 environment 的不同模板保留不同选中身份，链接发送真实 environment", () => {
    const item = { template_version_id: "v1", environment: "cpu-dev-diagnostics-r26", pool: "cpu" as const, default: false, jupyter: true, gpu_type_ids: [], max_gpu_cards: 0 };
    const choices = workspaceImageChoices([
      { ...item, template_slug: "lab-cpu-small", label: "CPU 通用", default: true },
      { ...item, template_slug: "lab-cpu-other", label: "CPU 第二模板" },
    ], "cpu", "");
    expect(choices).toHaveLength(2);
    expect(new Set(choices.map((choice) => choice.value)).size).toBe(2);
    expect(choices.map((choice) => choice.environment)).toEqual(["cpu-dev-diagnostics-r26", "cpu-dev-diagnostics-r26"]);
    expect(buildWorkspaceUrl(choices[1]!, "", 1)).toBe("/templates/lab-cpu-other/workspace?param.environment=cpu-dev-diagnostics-r26");
  });

  it("个人镜像链接只带 personal_image_id 和 GPU 参数", () => {
    const cpu = { ...base, kind: "personal" as const, pool: "cpu" as const, templateSlug: "lab-cpu-small", environment: "pi-1111", personalImageId: "11111111-1111-4111-8111-111111111111", gpuTypeIds: [], maxGpuCards: 0 };
    expect(buildWorkspaceUrl(cpu, "", 1)).toBe("/templates/lab-cpu-small/workspace?param.personal_image_id=11111111-1111-4111-8111-111111111111");
    expect(buildWorkspaceUrl({ ...base, kind: "personal", personalImageId: "11111111-1111-4111-8111-111111111111" }, "tesla-t4-16gb", 2))
      .toBe("/templates/lab-gpu-t4/workspace?param.gpu_type_id=tesla-t4-16gb&param.gpu_count=2&param.personal_image_id=11111111-1111-4111-8111-111111111111");
  });
});
