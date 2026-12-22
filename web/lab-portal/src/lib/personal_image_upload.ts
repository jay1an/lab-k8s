import { ApiError } from '../api/client'
import type { PortalApi } from '../api/client'
import type { PersonalImage } from '../api/personal_images'

function hex(buffer: ArrayBuffer): string {
  return Array.from(new Uint8Array(buffer)).map((value) => value.toString(16).padStart(2, '0')).join('')
}

export async function sha256Hex(data: ArrayBuffer | ArrayBufferView): Promise<string> {
  if (!globalThis.crypto?.subtle) throw new Error('当前浏览器不支持逐块校验。')
  return hex(await globalThis.crypto.subtle.digest('SHA-256', data as BufferSource))
}

export async function verifyUploadedPrefix(file: File, item: PersonalImage, chunkBytes: number): Promise<void> {
  if (item.size_bytes != null && file.size !== item.size_bytes) {
    throw new Error('文件大小与已开始的上传不一致，请选择原文件。')
  }
  if (item.offset <= 0) return
  const hashes = item.chunk_hashes ?? []
  const expected = Math.ceil(item.offset / chunkBytes)
  if (hashes.length !== expected || hashes.length === 0) {
    throw new Error('无法核对已上传内容，请撤销后重新导入。')
  }
  for (let index = 0; index < hashes.length; index += 1) {
    const start = index * chunkBytes
    const end = Math.min(start + chunkBytes, file.size)
    const actual = await sha256Hex(await file.slice(start, end).arrayBuffer())
    if (actual !== hashes[index]) {
      throw new Error('所选文件与已上传内容不一致，已停止上传；请选择原文件或撤销后重新导入。')
    }
  }
}

export async function uploadPersonalImageFile(
  api: PortalApi,
  item: PersonalImage,
  file: File,
  chunkBytes: number,
  options: { signal?: AbortSignal; onProgress?: (offset: number, total: number) => void } = {},
): Promise<PersonalImage> {
  if (!api.getPersonalImage || !api.uploadPersonalImageChunk || !api.completePersonalImage) {
    throw new Error('当前环境不支持个人镜像上传。')
  }
  if (!Number.isFinite(chunkBytes) || chunkBytes <= 0) throw new Error('上传配置无效。')
  let current = await api.getPersonalImage(item.id)
  if (current.status !== 'uploading') throw new Error('该镜像已不在上传阶段，请刷新列表。')
  if (current.size_bytes != null && file.size !== current.size_bytes) {
    throw new Error('文件大小与已开始的上传不一致，请选择原文件。')
  }
  await verifyUploadedPrefix(file, current, chunkBytes)
  options.onProgress?.(current.offset, current.size_bytes ?? file.size)
  while (current.offset < file.size) {
    if (options.signal?.aborted) throw new DOMException('Upload cancelled', 'AbortError')
    const offset = current.offset
    const chunk = file.slice(offset, Math.min(offset + chunkBytes, file.size))
    const digest = await sha256Hex(await chunk.arrayBuffer())
    try {
      const response = await api.uploadPersonalImageChunk(current.id, offset, chunk, digest, `${current.id}:${offset}`, options.signal)
      if (response.offset <= offset) throw new Error('服务端未推进上传进度，请重试。')
      current = { ...current, offset: response.offset }
      options.onProgress?.(current.offset, current.size_bytes ?? file.size)
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error
      if (!(error instanceof ApiError) || error.status !== 409) throw error
      const reconciled = await api.getPersonalImage(current.id)
      if (reconciled.status !== 'uploading') throw new Error('该镜像已不在上传阶段，请刷新列表。')
      if (reconciled.offset <= offset) throw new Error('上传进度冲突，请重试。')
      await verifyUploadedPrefix(file, reconciled, chunkBytes)
      current = reconciled
      options.onProgress?.(current.offset, current.size_bytes ?? file.size)
    }
  }
  return api.completePersonalImage(current.id, `complete-${current.id}`)
}

function readableMessage(message: string): string | null {
  const text = message.trim()
  if (!text || text.length > 200) return null
  return /[\u4e00-\u9fff]/.test(text) ? text : null
}

export function personalImageErrorMessage(error: unknown): string {
  if (error instanceof DOMException && error.name === 'AbortError') return '已取消。'
  if (error instanceof ApiError) {
    const serverMessage = readableMessage(error.message)
    if (serverMessage) return serverMessage
    if (error.status === 401) return '会话已过期，请重新登录。'
    if (error.status === 403) return '无权操作该镜像。'
    if (error.status === 404) return '镜像不存在或已不可用。'
    if (error.status === 409) return '状态已变化，请刷新后重试。'
    if (error.status === 413) return '文件超过允许的大小。'
    if (error.status === 0) return '网络中断，请重试。'
    return '服务暂不可用，请稍后重试。'
  }
  if (error instanceof Error) {
    const message = readableMessage(error.message)
    if (message) return message
    if (/fetch|network|load failed|timeout|timed out/i.test(error.message)) return '网络中断，请重试。'
  }
  return '操作失败，请重试。'
}
