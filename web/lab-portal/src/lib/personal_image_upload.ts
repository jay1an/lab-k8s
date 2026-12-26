import { ApiError } from '../api/client'
import type { PortalApi } from '../api/client'
import type { PersonalImage } from '../api/personal_images'

function hex(buffer: ArrayBuffer): string {
  return Array.from(new Uint8Array(buffer))
    .map((value) => value.toString(16).padStart(2, '0'))
    .join('')
}

export async function sha256Hex(data: ArrayBuffer | ArrayBufferView): Promise<string> {
  if (!globalThis.crypto?.subtle) throw new Error('当前浏览器不支持逐块校验。')
  return hex(await globalThis.crypto.subtle.digest('SHA-256', data as BufferSource))
}

function validateOffset(offset: number, size: number, chunkBytes: number) {
  if (!Number.isSafeInteger(chunkBytes) || chunkBytes <= 0) throw new Error('上传配置无效。')
  if (
    !Number.isSafeInteger(offset) ||
    offset < 0 ||
    offset > size ||
    (offset !== size && offset % chunkBytes !== 0)
  ) {
    throw new Error('上传进度异常，请刷新后重试。')
  }
}

function checkCancel(signal?: AbortSignal) {
  if (signal?.aborted) throw new DOMException('Upload cancelled', 'AbortError')
}

export async function verifyUploadedPrefix(
  file: File,
  item: PersonalImage,
  chunkBytes: number,
  signal?: AbortSignal,
): Promise<void> {
  checkCancel(signal)
  validateOffset(item.offset, file.size, chunkBytes)
  if (item.size_bytes != null && file.size !== item.size_bytes) {
    throw new Error('文件大小与已开始的上传不一致，请选择原文件。')
  }
  const hashes = item.chunk_hashes ?? []
  const expected = Math.ceil(item.offset / chunkBytes)
  if (hashes.length !== expected) {
    throw new Error('无法核对已上传内容，请撤销后重新导入。')
  }
  for (let index = 0; index < hashes.length; index += 1) {
    checkCancel(signal)
    const start = index * chunkBytes
    const end = Math.min(start + chunkBytes, file.size)
    const actual = await sha256Hex(await file.slice(start, end).arrayBuffer())
    checkCancel(signal)
    if (actual !== hashes[index]) {
      throw new Error('所选文件与已上传内容不一致，已停止上传。请选择原文件或撤销后重新导入。')
    }
  }
}

function retryDelay(ms: number, signal?: AbortSignal): Promise<void> {
  checkCancel(signal)
  return new Promise((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer)
      reject(new DOMException('Upload cancelled', 'AbortError'))
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', abort)
      resolve()
    }, ms)
    signal?.addEventListener('abort', abort, { once: true })
  })
}

// Only the image's own resumable operations may be retried here. Never
// create another upload when a response is lost.
async function retryTransfer<T>(operation: () => Promise<T>, signal?: AbortSignal): Promise<T> {
  const delays = [500, 1500]
  for (let attempt = 0; ; attempt += 1) {
    checkCancel(signal)
    try {
      const result = await operation()
      checkCancel(signal)
      return result
    } catch (error) {
      checkCancel(signal)
      if (
        attempt >= delays.length ||
        !(error instanceof ApiError) ||
        !error.retryable ||
        ![0, 502, 503, 504].includes(error.status)
      ) {
        throw error
      }
      await retryDelay(delays[attempt], signal)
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
  const { signal, onProgress } = options
  const get = api.getPersonalImage.bind(api)
  const put = api.uploadPersonalImageChunk.bind(api)
  const complete = api.completePersonalImage.bind(api)
  const confirmedOffset = async (minimum: number) => {
    const current = await retryTransfer(() => get(item.id), signal)
    if (current.id !== item.id || current.status !== 'uploading')
      throw new Error('该镜像已不在上传阶段，请刷新列表。')
    if (current.offset < minimum) throw new Error('上传进度冲突，请刷新后重试。')
    await verifyUploadedPrefix(file, current, chunkBytes, signal)
    return current.offset
  }
  let offset = await confirmedOffset(0)
  onProgress?.(offset, file.size)
  while (offset < file.size) {
    checkCancel(signal)
    const end = Math.min(offset + chunkBytes, file.size)
    const chunk = file.slice(offset, end)
    const digest = await sha256Hex(await chunk.arrayBuffer())
    const key = item.id + ':' + offset
    let next: number | undefined
    try {
      const reply = await retryTransfer(() => put(item.id, offset, chunk, digest, key, signal), signal)
      next = reply.offset
      validateOffset(next, file.size, chunkBytes)
      if (next < end) throw new Error('服务端未推进上传进度，请重试。')
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 409) throw error
    }
    // A second tab may have advanced even a successful request. Verify
    // every skipped chunk against this file before moving the cursor.
    offset = next === end ? end : await confirmedOffset(next ?? end)
    onProgress?.(offset, file.size)
  }
  return retryTransfer(() => complete(item.id, 'complete-' + item.id), signal)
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
