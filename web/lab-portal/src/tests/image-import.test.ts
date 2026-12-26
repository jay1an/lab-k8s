import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { webcrypto } from 'node:crypto'
import { File as NodeFile } from 'node:buffer'
import { ApiError } from '../api/client'
import type { PersonalImage } from '../api/personal_images'
import { useImageImport } from '../hooks/useImageImport'
import { chooseImageFile, emptyImage, importRequest } from '../lib/image_import'

const api = vi.hoisted(() => ({
  createPersonalImage: vi.fn(),
  getPersonalImage: vi.fn(),
  uploadPersonalImageChunk: vi.fn(),
  completePersonalImage: vi.fn(),
  revokePersonalImage: vi.fn(),
}))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ api }) }))

const limits = {
  enabled: true,
  max_bytes: 1000,
  chunk_bytes: 8,
  registries: [],
  private_only: true,
  cpu_only: true,
}
const image: PersonalImage = {
  name: 'test',
  id: 'id',
  source: 'upload',
  status: 'uploading',
  pool: 'cpu',
  visibility: 'private',
  offset: 0,
  size_bytes: 4,
  created_at: '2026-12-25T00:00:00Z',
}
const file = (name: string) => new NodeFile(['test'], name) as unknown as File
const draft = chooseImageFile(emptyImage, file('test.tar'))
const done = { ...image, offset: 4, status: 'checking' }

beforeEach(() => {
  vi.stubGlobal('crypto', webcrypto)
  api.getPersonalImage.mockResolvedValue(image)
  api.uploadPersonalImageChunk.mockResolvedValue({ offset: 4 })
  api.completePersonalImage.mockResolvedValue(done)
})
afterEach(() => {
  cleanup()
  vi.resetAllMocks()
  vi.unstubAllGlobals()
})

it('自动名称保留完整文件名、遵守中英文长度，替换文件不覆盖手改名称', () => {
  const next = chooseImageFile(draft, file('a'.repeat(90) + '.tar'))
  expect(next.name).toBe('a'.repeat(90))
  const wide = chooseImageFile(next, file('资料📚'.repeat(40) + '.tar'))
  expect(wide.name).toBe('资料📚'.repeat(20))
  expect(importRequest(wide, limits).name).toBe(wide.name)
  expect(chooseImageFile({ ...wide, name: '自己取名' }, file('another.tar')).name).toBe('自己取名')
  expect(() => importRequest({ ...wide, name: '模型'.repeat(34) }, limits)).toThrow('名称太长')
  expect(() => importRequest({ ...wide, pool: 'gpu-standard' }, limits)).toThrow('CPU')
  expect(importRequest({ ...wide, allowPublic: true }, limits).allow_public).toBe(false)
})

it('首次创建丢响应时复用请求号，明确失败后再重试才申请新号', async () => {
  api.createPersonalImage
    .mockRejectedValueOnce(new ApiError({ status: 0, code: 'NETWORK', message: 'lost', uncertainWrite: true }))
    .mockRejectedValueOnce(new ApiError({ status: 503, code: 'UNAVAILABLE', message: 'unavailable' }))
    .mockResolvedValueOnce(image)
  const changed = vi.fn()
  const { result } = renderHook(() => useImageImport(null, limits, changed))
  for (let i = 0; i < 3; i++) await act(() => result.current.submit(draft))
  const calls = api.createPersonalImage.mock.calls.map((args) => args[1])
  expect(calls[0]).toBeTruthy()
  expect(calls[0]).toBe(calls[1])
  expect(calls[1]).not.toBe(calls[2])
  expect(changed).toHaveBeenCalledTimes(1)
  expect(result.current.item).toEqual(done)
})

it('暂停前的响应再晚也不能覆盖续传结果', async () => {
  let previous!: () => void
  api.uploadPersonalImageChunk.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        previous = () => resolve({ offset: 4 })
      }),
  )
  const changed = vi.fn()
  const { result } = renderHook(() => useImageImport(image, limits, changed))
  let running!: Promise<void>
  act(() => {
    running = result.current.submit(draft)
  })
  await waitFor(() => expect(api.uploadPersonalImageChunk).toHaveBeenCalledTimes(1))
  act(() => result.current.pause())
  await act(() => result.current.submit(draft))
  await act(async () => {
    previous()
    await running
  })
  expect(changed).toHaveBeenCalledTimes(1)
  expect(api.completePersonalImage).toHaveBeenCalledTimes(1)
  expect(result.current.item).toEqual(done)
  expect(result.current.error).toBe('')
})

it('取消时镜像已经提交就只刷新列表，不提供重复撤销', async () => {
  api.uploadPersonalImageChunk.mockImplementationOnce(
    (_id, _offset, _file, _digest, _key, signal: AbortSignal) =>
      new Promise((_resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason))),
  )
  api.revokePersonalImage.mockRejectedValueOnce(
    new ApiError({ status: 409, code: 'CONFLICT', message: '镜像状态已变化。' }),
  )
  const changed = vi.fn()
  const { result } = renderHook(() => useImageImport(image, limits, changed))
  act(() => {
    void result.current.submit(draft)
  })
  await waitFor(() => expect(api.uploadPersonalImageChunk).toHaveBeenCalledTimes(1))
  await act(() => result.current.cancel!())
  expect(result.current.phase).toBe('stale')
  expect(result.current.closed).toBe(true)
  expect(result.current.error).toContain('状态已变化')
  expect(changed).toHaveBeenCalledTimes(1)
  expect(api.completePersonalImage).not.toHaveBeenCalled()
})
