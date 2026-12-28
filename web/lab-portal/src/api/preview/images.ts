import type {
  PersonalImage,
  PersonalImageAdminAction,
  PersonalImageCapabilities,
  PersonalImageCreate,
} from '../personal_images'
import { UUID, at, clone, fail, requireAdmin, sleep } from './shared'
import type { PortalApi } from '../client'
import type { PreviewState } from './shared'

function fixtureDigest(seed: string): string {
  let state = 2166136261
  let hex = ''
  for (let index = 0; index < 64; index += 1) {
    state = Math.imul(state ^ (seed.charCodeAt(index % seed.length) + index), 16777619) >>> 0
    hex += (state & 15).toString(16)
  }
  return `sha256:${hex}`
}

export function imageApi(state: PreviewState) {
  let personalSeq = 0
  const personalRegistries = ['registry.example/public/']
  const personalMaxBytes = 8 * 1024 ** 3
  const ownerId = state.me.subject.coder_user_id
  const ownerLabel = state.me.subject.display_name ?? state.me.subject.username
  const readyCpuId = UUID('pi-ready-cpu-r57')
  const readyGpuId = UUID('pi-ready-gpu-r57')
  const pendingImageId = UUID('pi-pending-cpu-r57')
  const checks = [
    { name: 'archive', ok: true, message: '归档格式可读' },
    { name: 'image', ok: true, message: 'linux/amd64 单镜像' },
    { name: 'startup', ok: true, message: '基础启动检查通过' },
  ]
  const personalImages: PersonalImage[] = [
    {
      id: readyCpuId,
      name: '我的 CPU 镜像',
      pool: 'cpu',
      source: 'upload',
      status: 'ready',
      visibility: 'private',
      offset: 4096,
      size_bytes: 4096,
      created_at: at(-3),
      digest: fixtureDigest('ready-cpu-r57'),
      jupyter: true,
      environment: `pi-${readyCpuId.replace(/-/g, '').toLowerCase()}`,
      allow_public: true,
      owner_id: ownerId,
      owner_label: ownerLabel,
      checks,
    },
    {
      id: readyGpuId,
      name: '我的 T4 镜像',
      pool: 'gpu-standard',
      source: 'registry',
      status: 'ready',
      visibility: 'private',
      offset: 0,
      size_bytes: null,
      created_at: at(-2),
      digest: fixtureDigest('ready-gpu-r57'),
      jupyter: true,
      environment: `pi-${readyGpuId.replace(/-/g, '').toLowerCase()}`,
      allow_public: false,
      reference: 'registry.example/public/demo/t4:1',
      owner_id: ownerId,
      owner_label: ownerLabel,
      checks,
    },
    {
      id: pendingImageId,
      name: '待审核 CPU 镜像',
      pool: 'cpu',
      source: 'upload',
      status: 'pending',
      visibility: 'private',
      offset: 2048,
      size_bytes: 2048,
      created_at: at(-1),
      digest: fixtureDigest('pending-cpu-r57'),
      jupyter: true,
      environment: `pi-${pendingImageId.replace(/-/g, '').toLowerCase()}`,
      allow_public: true,
      owner_id: ownerId,
      owner_label: ownerLabel,
      checks,
    },
  ]
  const personalForList = (item: PersonalImage): PersonalImage => {
    const copy = clone(item)
    delete copy.chunk_hashes
    return copy
  }
  const advancePersonal = (item: PersonalImage, from: string, to: string, delay = 600) => {
    window.setTimeout(() => {
      if (item.status === from) item.status = to
    }, delay)
  }

  return {
    async listWorkspaceImages(): Promise<{ items: import('../environments').WorkspaceImage[] }> {
      await sleep()
      return {
        items: [
          {
            template_slug: 'lab-cpu-small',
            template_version_id: '9dac2333',
            environment: 'cpu-dev-diagnostics-r26',
            label: 'CPU 通用',
            pool: 'cpu',
            default: true,
            jupyter: true,
            gpu_type_ids: [],
            max_gpu_cards: 0,
          },
          {
            template_slug: 'lab-cpu-other',
            template_version_id: '9914dd6c-0317-4dff-b499-7da3c4c962b9',
            environment: 'cpu-dev-diagnostics-r26',
            label: 'CPU 第二模板',
            pool: 'cpu',
            default: false,
            jupyter: true,
            gpu_type_ids: [],
            max_gpu_cards: 0,
          },
          {
            template_slug: 'lab-cpu-small',
            template_version_id: '8b4e536d',
            environment: 'cpu-vscode-web-v4-145-2',
            label: 'CPU · VS Code',
            pool: 'cpu',
            default: false,
            jupyter: false,
            gpu_type_ids: [],
            max_gpu_cards: 0,
          },
          {
            template_slug: 'lab-gpu-t4',
            template_version_id: 'c6520313',
            environment: 'gpu-t4-pytorch-r33',
            label: 'GPU · PyTorch',
            pool: 'gpu-standard',
            default: true,
            jupyter: true,
            gpu_type_ids: ['tesla-t4-16gb'],
            max_gpu_cards: 1,
          },
          ...personalImages
            .filter((item) => item.status === 'ready')
            .map((item) => ({
              template_slug: item.pool === 'cpu' ? 'lab-cpu-small' : 'lab-gpu-t4',
              template_version_id: item.digest ?? item.id,
              environment: item.environment ?? `pi-${item.id.replace(/-/g, '').toLowerCase()}`,
              label: item.name,
              pool: item.pool,
              default: false,
              jupyter: item.jupyter ?? true,
              gpu_type_ids: item.pool === 'gpu-standard' ? ['tesla-t4-16gb'] : [],
              max_gpu_cards: item.pool === 'gpu-standard' ? 1 : 0,
              kind: 'personal' as const,
              personal_image_id: item.id,
              visibility: item.visibility as 'private' | 'public',
            })),
        ],
      }
    },

    async listPersonalImageCapabilities(): Promise<PersonalImageCapabilities> {
      await sleep(80)
      return {
        enabled: true,
        chunk_bytes: 8 * 1024 * 1024,
        max_bytes: personalMaxBytes,
        registries: [...personalRegistries],
      }
    },

    async listMyPersonalImages(): Promise<{ items: PersonalImage[] }> {
      await sleep()
      return { items: personalImages.map(personalForList) }
    },

    async getPersonalImage(id: string): Promise<PersonalImage> {
      await sleep()
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      const copy = clone(item)
      if (!(item.status === 'uploading' && item.offset > 0)) delete copy.chunk_hashes
      return copy
    },

    async createPersonalImage(body: PersonalImageCreate): Promise<PersonalImage> {
      await sleep(180)
      const name = body.name?.trim()
      if (!name) fail(400, 'VALIDATION_FAILED', '请填写镜像名称。')
      if (body.pool !== 'cpu' && body.pool !== 'gpu-standard') fail(400, 'VALIDATION_FAILED', '资源池无效。')
      if (body.source !== 'upload' && body.source !== 'registry') fail(400, 'VALIDATION_FAILED', '来源无效。')
      const id = UUID(`pi-${Date.now()}-${++personalSeq}`)
      const created_at = new Date().toISOString()
      const environment = `pi-${id.replace(/-/g, '').toLowerCase()}`
      let item: PersonalImage
      if (body.source === 'upload') {
        if (!Number.isInteger(body.size_bytes) || (body.size_bytes ?? 0) <= 0)
          fail(400, 'VALIDATION_FAILED', '请选择有效的镜像文件。')
        if ((body.size_bytes ?? 0) > personalMaxBytes) fail(413, 'VALIDATION_FAILED', '文件超过允许的大小。')
        item = {
          id,
          name,
          pool: body.pool,
          source: 'upload',
          status: 'uploading',
          visibility: 'private',
          offset: 0,
          size_bytes: body.size_bytes!,
          created_at,
          jupyter: true,
          environment,
          allow_public: body.allow_public === true,
          owner_id: ownerId,
          owner_label: ownerLabel,
          chunk_hashes: [],
        }
      } else {
        const reference = body.reference?.trim() ?? ''
        if (
          !reference ||
          reference.includes('://') ||
          /\s|@/.test(reference.replace(/@sha256:[0-9a-f]{64}$/i, ''))
        ) {
          fail(400, 'VALIDATION_FAILED', '请填写允许的公开仓库引用。')
        }
        if (!personalRegistries.some((prefix) => reference.startsWith(prefix))) {
          fail(400, 'VALIDATION_FAILED', '该仓库不在允许列表中。')
        }
        item = {
          id,
          name,
          pool: body.pool,
          source: 'registry',
          status: 'checking',
          visibility: 'private',
          offset: 0,
          size_bytes: null,
          created_at,
          digest: fixtureDigest(reference),
          jupyter: true,
          environment,
          allow_public: body.allow_public === true,
          reference,
          owner_id: ownerId,
          owner_label: ownerLabel,
          checks,
        }
        advancePersonal(item, 'checking', 'pending')
      }
      personalImages.unshift(item)
      return personalForList(item)
    },

    async uploadPersonalImageChunk(
      id: string,
      offset: number,
      chunk: Blob,
      sha256: string,
      _idempotencyKey: string,
      signal?: AbortSignal,
    ): Promise<{ offset: number }> {
      await sleep(120)
      if (signal?.aborted) throw new DOMException('Upload cancelled', 'AbortError')
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.status !== 'uploading') fail(409, 'CONFLICT', '该镜像已不在上传阶段。')
      if (offset !== item.offset) fail(409, 'CONFLICT', '上传进度已变化，请重新读取。')
      if (!/^[0-9a-f]{64}$/.test(sha256) || chunk.size <= 0) fail(400, 'VALIDATION_FAILED', '分块校验信息无效。')
      if (item.size_bytes != null && offset + chunk.size > item.size_bytes)
        fail(409, 'CONFLICT', '分块超过文件长度。')
      item.chunk_hashes = [...(item.chunk_hashes ?? []), sha256]
      item.offset = offset + chunk.size
      return { offset: item.offset }
    },

    async completePersonalImage(id: string): Promise<PersonalImage> {
      await sleep(180)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.status !== 'uploading') fail(409, 'CONFLICT', '该镜像不在上传阶段。')
      if (item.size_bytes == null || item.offset !== item.size_bytes) fail(409, 'CONFLICT', '上传尚未完成。')
      item.digest = fixtureDigest((item.chunk_hashes ?? []).join(':') || item.id)
      item.checks = checks
      delete item.chunk_hashes
      item.status = 'checking'
      advancePersonal(item, 'checking', 'pending')
      return personalForList(item)
    },

    async retryPersonalImage(id: string): Promise<PersonalImage> {
      await sleep(180)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.status !== 'failed') fail(409, 'CONFLICT', '只有失败的镜像可以重试。')
      item.status = 'checking'
      item.reason = undefined
      advancePersonal(item, 'checking', 'pending')
      return personalForList(item)
    },

    async revokePersonalImage(id: string, _key: string, expectedStatus: string): Promise<PersonalImage> {
      await sleep(140)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.visibility !== 'private') fail(403, 'ACCESS_DENIED', '只有私有镜像可以由本人撤销。')
      if (item.status !== expectedStatus) fail(409, 'CONFLICT', '镜像状态已变化，请刷新后确认。')
      item.status = 'revoked'
      item.reason = '本人撤销'
      delete item.chunk_hashes
      return personalForList(item)
    },

    async adminListPersonalImages(): Promise<{ items: PersonalImage[] }> {
      await sleep()
      requireAdmin(state)
      return {
        items: personalImages.map((item) => ({
          ...personalForList(item),
          owner_id: ownerId,
          owner_label: ownerLabel,
          checks: item.checks ?? checks,
        })),
      }
    },

    async adminPersonalImageAction(
      id: string,
      action: PersonalImageAdminAction,
      body: { digest: string; reason: string },
    ): Promise<PersonalImage> {
      await sleep(160)
      requireAdmin(state)
      const item = personalImages.find((candidate) => candidate.id === id)
      if (!item) fail(404, 'NOT_FOUND', '个人镜像不存在。')
      if (item.digest && item.digest !== body.digest) fail(409, 'CONFLICT', '镜像摘要已变化，请刷新后重新确认。')
      if ((action === 'reject' || action === 'revoke') && !body.reason?.trim())
        fail(400, 'VALIDATION_FAILED', '请填写原因。')
      if (action === 'approve') {
        if (item.visibility !== 'private') fail(409, 'CONFLICT', '只有私有镜像可以批准。')
        if (item.status !== 'pending') fail(409, 'CONFLICT', '该镜像不在待审核阶段。')
        item.status = 'preparing'
        advancePersonal(item, 'preparing', 'ready')
      } else if (action === 'reject') {
        if (item.status !== 'pending') fail(409, 'CONFLICT', '该镜像不在待审核阶段。')
        item.status = 'rejected'
        item.reason = body.reason.trim()
      } else if (action === 'publish') {
        if (item.status !== 'ready') fail(409, 'CONFLICT', '只有可用镜像可以公开。')
        if (item.allow_public !== true) fail(409, 'CONFLICT', '上传者未同意公开。')
        item.visibility = 'public'
      } else if (action === 'revoke') {
        item.status = 'revoked'
        item.reason = body.reason.trim()
      }
      return personalForList(item)
    },
  } satisfies Partial<PortalApi>
}
