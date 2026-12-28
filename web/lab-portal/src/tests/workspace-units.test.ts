import { describe, expect, it } from 'vitest'
import sizes from '../../../../services/lab-policy/internal/model/testdata/workspace_sizes.json'
import { checkSize } from '../api/coderWorkspaces'
import type { AdminUser, Me } from '../api/types'
import observed from '../fixtures/r13-observed-state.json'
import { formatCpuLimit, formatLimit, formatSpec } from '../lib/format'
import { memberPatch, memberSettings } from '../lib/memberBudget'
import { requestInput } from '../lib/requestInput'

const member = {
  ...observed.admin_users[0],
  settings_revision: 'unchanged',
  limits: {},
} as unknown as AdminUser

function application(vcpu: string, memory: string) {
  return requestInput(
    { vcpu, memory, gpu: '0', duration: '1', reason: '运行代码' },
    { pool: 'cpu', task: false, maxCards: 0, maxHours: 24 },
  )
}

function check(cpu: string, memory: string, cpu_millicores: number, memory_bytes: number) {
  const me = {
    home: { status: 'READY', quota: { configured: true } },
    usage: { usage_source: 'ledger', effective: { cpu_millicores, memory_bytes, workspaces: 1 }, usage: {} },
  } as Me
  return checkSize(cpu, memory, me).message
}

describe('申请、额度、工作区和 Policy 使用同一份规格样例', () => {
  it.each(sizes)('$cpu 核，$memory GiB', ({ cpu, memory, millicores, bytes }) => {
    const input = application(cpu, memory)
    expect(input.validation).toBeNull()
    const limits = { cpu_millicores: millicores, memory_bytes: bytes }
    expect(input.body?.spec).toMatchObject(limits)
    expect(input.spec).toEqual(input.body?.spec)
    expect(formatCpuLimit(millicores)).toBe(cpu + ' vCPU')
    expect(formatLimit(bytes)).toBe(memory + ' GiB')
    expect(formatSpec(input.spec)).toBe(cpu + ' vCPU · ' + memory + ' GiB 内存')
    const draft = memberSettings(member)
    draft.limits.cpu_millicores = cpu
    draft.limits.memory_bytes = memory
    expect(memberPatch(member, draft, '调整').limits).toEqual(limits)
    expect(memberSettings({ ...member, limits })).toEqual(draft)
    expect(check(cpu, memory, millicores, bytes)).toBe('')
    expect(check(cpu, memory, millicores - 1, bytes)).toMatch(/CPU/)
    expect(check(cpu, memory, millicores, bytes - 1)).toMatch(/内存/)
  })
  it('额外的小数位不应在提交时被静默舍入', () => {
    expect(application('1.0006', '2').body).toBeNull()
    expect(application('1', '2.0004').body).toBeNull()
    for (const text of ['1.0006', '1e-900', '0.000000000000000000001']) {
      const draft = memberSettings(member)
      draft.limits.cpu_millicores = text
      expect(() => memberPatch(member, draft, '检查')).toThrow(/CPU/)
    }
  })
  it('管理员仍可保存精确到 MiB 的历史容量，清空与设置为零含义不同', () => {
    const draft = memberSettings(member)
    draft.limits.memory_bytes = '1.0009765625'
    draft.limits.cpu_millicores = '0'
    const limits = memberPatch(member, draft, '保留').limits
    expect(limits).toEqual({ memory_bytes: 1025 * 2 ** 20, cpu_millicores: 0 })
    const current = { ...member, limits: limits! }
    expect(memberSettings(current)).toEqual(draft)
    draft.limits.cpu_millicores = ''
    expect(memberPatch(current, draft, '清除').limits).toEqual({ cpu_millicores: null })
  })
  it('不把超出单个工作区上限的数值当成可用规格', () => {
    expect(check('64.001', '2', 66000, 4 * 2 ** 30)).toMatch(/64/)
    expect(check('1', '1024.001', 2000, 1030 * 2 ** 30)).toMatch(/1024/)
  })
})
