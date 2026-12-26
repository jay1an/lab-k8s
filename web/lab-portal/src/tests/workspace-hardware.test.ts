import { describe, expect, it, vi } from 'vitest'
import type { GPUType, WorkspaceImage } from '../api/environments'
import { singleNodeCards } from '../lib/workspace_capacity'
import { isGpuTemplate, legacyGpuTemplate, matchesWorkspaceHardware, supportsPortalHardware, workspaceGpuLabel } from '../lib/workspaceHardware'

// No synthetic hardware is shipped in the public profile or in API fixtures.
vi.mock('../../../../services/lab-policy/internal/model/workspace_templates.json', () => ({
  default: [
    { slug: 'test-cpu', pool: 'cpu', gpu_type_id: '', model: '', short_model: '', max_cards: 0, legacy_cards: 0 },
    { slug: 'test-gpu', pool: 'gpu-standard', gpu_type_id: 'test-80gb',
      model: 'Test Device', short_model: 'Test', max_cards: 8, legacy_cards: 0 },
  ],
}))

describe('工作区硬件采用已核对的模板配置', () => {
  const image: WorkspaceImage = {
    template_slug: 'test-gpu', template_version_id: 'build', environment: 'notebook', pool: 'gpu-standard',
    default: true, jupyter: true, label: 'Test', gpu_type_ids: ['test-80gb'], max_gpu_cards: 8,
  }
  it('同一个版本可支持新型号和八张卡，不能假设旧环境也能使用', () => {
    expect(isGpuTemplate('test-gpu')).toBe(true)
    expect(workspaceGpuLabel('test-gpu')).toBe('Test')
    expect(workspaceGpuLabel('unknown')).toBe('GPU')
    expect(isGpuTemplate('lab-gpu-t4')).toBe(false)
    expect(legacyGpuTemplate('test-80gb')).toBeUndefined()
    for (const n of [1, 2, 4, 8]) expect(supportsPortalHardware(image, 'test-80gb', n)).toBe(true)
    for (const n of [-1, 0, 1.5, 9, NaN, Infinity]) expect(matchesWorkspaceHardware('test-gpu', 'test-80gb', n)).toBe(false)
    expect(matchesWorkspaceHardware('test-cpu', '', 0)).toBe(true)
    expect(matchesWorkspaceHardware('test-cpu', 'test-80gb', 0)).toBe(false)
    expect(matchesWorkspaceHardware('unknown', '', 0)).toBe(false)
  })
  it('版本主动限卡、类型冲突或目录有歧义时保守处理', () => {
    expect(supportsPortalHardware({ ...image, max_gpu_cards: 4 }, 'test-80gb', 4)).toBe(true)
    for (const variant of [
      { max_gpu_cards: 4 }, { max_gpu_cards: 0 }, { max_gpu_cards: 9 }, { gpu_type_ids: [] },
      { gpu_type_ids: ['test-80gb', 'unknown'] }, { gpu_type_ids: ['other'] },
      { pool: 'gpu-premium' as const }, { template_slug: 'unknown' },
    ]) expect(supportsPortalHardware({ ...image, ...variant }, 'test-80gb', 8)).toBe(false)
  })
  it('两台各四张不能当成单机八张，未知与旧版缺少字段分开处理', () => {
    const type = { capacity_known: true, whole_card: true, schedulable: true, available: 8 } as GPUType
    expect(singleNodeCards({ ...type, max_single_node: 4 })).toBe(4)
    expect(singleNodeCards({ ...type, max_single_node: 8 })).toBe(8)
    expect(singleNodeCards({ ...type, max_single_node: null })).toBeNull()
    expect(singleNodeCards(type)).toBe(1)
    expect(singleNodeCards({ ...type, max_single_node: 0 })).toBe(0)
  })
})
