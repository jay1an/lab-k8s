import { File as NodeFile } from "node:buffer";
import { webcrypto } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PortalApi } from "../api/client";
import type { PersonalImage } from "../api/personal_images";
import { personalImageErrorMessage, sha256Hex, uploadPersonalImageFile, verifyUploadedPrefix } from "../lib/personal_image_upload";

const item: PersonalImage = {
  id: "11111111-1111-4111-8111-111111111111",
  name: "测试镜像",
  pool: "cpu",
  source: "upload",
  status: "uploading",
  visibility: "private",
  offset: 0,
  size_bytes: 5,
  created_at: "2026-12-22T00:00:00Z",
  chunk_hashes: [],
};

beforeEach(() => {
  if (!globalThis.crypto?.subtle) vi.stubGlobal("crypto", webcrypto);
});
afterEach(() => { vi.unstubAllGlobals(); });

function fileOf(bytes: number[]): File {
  return new NodeFile([new Uint8Array(bytes)], "image.tar") as unknown as File;
}

describe("R57 personal image upload", () => {
  it("逐块 SHA-256 与上传分块一致", async () => {
    const file = fileOf([1, 2, 3, 4, 5]);
    expect(await sha256Hex(await file.slice(0, 2).arrayBuffer())).toMatch(/^[0-9a-f]{64}$/);
    expect(await sha256Hex(new TextEncoder().encode("abc"))).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  });

  it("重选同文件按已传块核对；错文件或缺失块哈希会拒绝续传", async () => {
    const file = fileOf([1, 2, 3, 4, 5]);
    const hashes = [await sha256Hex(await file.slice(0, 2).arrayBuffer()), await sha256Hex(await file.slice(2, 4).arrayBuffer())];
    const resume = { ...item, offset: 4, chunk_hashes: hashes };
    await expect(verifyUploadedPrefix(file, resume, 2)).resolves.toBeUndefined();
    await expect(verifyUploadedPrefix(fileOf([9, 2, 3, 4, 5]), resume, 2)).rejects.toThrow(/不一致/);
    await expect(verifyUploadedPrefix(file, { ...item, offset: 4, chunk_hashes: hashes.slice(0, 1) }, 2)).rejects.toThrow(/无法核对/);
    await expect(verifyUploadedPrefix(file, { ...resume, size_bytes: 6 }, 2)).rejects.toThrow(/文件大小/);
  });

  it("逐块上传并报告服务端确认的进度，最后 complete", async () => {
    const file = fileOf([1, 2, 3, 4, 5]);
    const calls: number[] = [];
    const progress: Array<[number, number]> = [];
    const api = {
      getPersonalImage: vi.fn(async () => ({ ...item, offset: 0, chunk_hashes: [] })),
      uploadPersonalImageChunk: vi.fn(async (_id: string, offset: number, chunk: Blob) => { calls.push(offset); return { offset: offset + chunk.size }; }),
      completePersonalImage: vi.fn(async () => ({ ...item, status: "checking", offset: 5 })),
    } as unknown as PortalApi;
    const result = await uploadPersonalImageFile(api, item, file, 2, { onProgress: (offset, total) => progress.push([offset, total]) });
    expect(calls).toEqual([0, 2, 4]);
    expect(progress).toEqual([[0, 5], [2, 5], [4, 5], [5, 5]]);
    expect(api.completePersonalImage).toHaveBeenCalledTimes(1);
    expect(result.status).toBe("checking");
  });

  it("409 后重新读取权威进度并核对已传块再继续", async () => {
    const file = fileOf([1, 2, 3, 4, 5]);
    const hashes = [await sha256Hex(await file.slice(0, 2).arrayBuffer()), await sha256Hex(await file.slice(2, 4).arrayBuffer())];
    let gets = 0;
    const calls: number[] = [];
    const { ApiError } = await import("../api/client");
    const api = {
      getPersonalImage: vi.fn(async () => {
        gets += 1;
        return gets === 1 ? { ...item, offset: 0, chunk_hashes: [] } : { ...item, offset: 4, chunk_hashes: hashes };
      }),
      uploadPersonalImageChunk: vi.fn(async (_id: string, offset: number, chunk: Blob) => {
        calls.push(offset);
        if (offset === 2) throw new ApiError({ status: 409, code: "CONFLICT", message: "conflict" });
        return { offset: offset + chunk.size };
      }),
      completePersonalImage: vi.fn(async () => ({ ...item, status: "checking", offset: 5 })),
    } as unknown as PortalApi;
    await uploadPersonalImageFile(api, item, file, 2);
    expect(calls).toEqual([0, 2, 4]);
    expect(gets).toBe(2);
    expect(api.completePersonalImage).toHaveBeenCalledTimes(1);
  });

  it("网络中断后重试从权威进度核对并继续", async () => {
    const file = fileOf([1, 2, 3, 4, 5]);
    let server = { ...item, offset: 0, chunk_hashes: [] as string[] };
    let failOnce = true;
    const upload = vi.fn(async (_id: string, offset: number, chunk: Blob, sha: string) => {
      if (offset === 2 && failOnce) { failOnce = false; throw new Error("network interrupted"); }
      server = { ...server, offset: offset + chunk.size, chunk_hashes: [...server.chunk_hashes, sha] };
      return { offset: server.offset };
    });
    const api = {
      getPersonalImage: vi.fn(async () => ({ ...server })),
      uploadPersonalImageChunk: upload,
      completePersonalImage: vi.fn(async () => ({ ...server, status: "checking", offset: 5 })),
    } as unknown as PortalApi;
    await expect(uploadPersonalImageFile(api, item, file, 2)).rejects.toThrow(/network interrupted/);
    await uploadPersonalImageFile(api, item, file, 2);
    expect(upload.mock.calls.map((call) => call[1])).toEqual([0, 2, 2, 4]);
    expect(api.completePersonalImage).toHaveBeenCalledTimes(1);
  });

  it("学生错误文案不回显内部英文，保留服务端可操作中文原因", async () => {
    expect(personalImageErrorMessage(new Error("TypeError: Failed to fetch"))).toBe("网络中断，请重试。");
    expect(personalImageErrorMessage(new Error("Internal server error"))).toBe("操作失败，请重试。");
    expect(personalImageErrorMessage(new Error("请选择原镜像文件继续上传。"))).toBe("请选择原镜像文件继续上传。");
    const { ApiError } = await import("../api/client");
    expect(personalImageErrorMessage(new ApiError({ status: 409, code: "CONFLICT", message: "该镜像已不在上传阶段。" }))).toBe("该镜像已不在上传阶段。");
    expect(personalImageErrorMessage(new ApiError({ status: 503, code: "UNAVAILABLE", message: "downstream unavailable" }))).toBe("服务暂不可用，请稍后重试。");
  });

  it("AbortSignal 取消后不再发送后续块", async () => {
    const file = fileOf([1, 2, 3, 4, 5]);
    const controller = new AbortController();
    const upload = vi.fn(async (_id: string, _offset: number, chunk: Blob) => ({ offset: chunk.size }));
    const api = {
      getPersonalImage: vi.fn(async () => ({ ...item, offset: 0, chunk_hashes: [] })),
      uploadPersonalImageChunk: upload,
      completePersonalImage: vi.fn(),
    } as unknown as PortalApi;
    controller.abort();
    await expect(uploadPersonalImageFile(api, item, file, 2, { signal: controller.signal })).rejects.toMatchObject({ name: "AbortError" });
    expect(upload).not.toHaveBeenCalled();
  });
});
