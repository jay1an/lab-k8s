import { describe, expect, it } from 'vitest'
import type { AdminUser } from '../api/types'
import observed from '../fixtures/r13-observed-state.json'
import { compareEdits, memberPatch, memberSettings } from '../lib/memberBudget'

const user = {
  ...observed.admin_users[0],
  settings_revision: 'seen',
  training_access: { enabled: true, mode: 'shared', revision: 2 },
} as unknown as AdminUser

describe('单独开通的训练账号', () => {
  it('调整训练方式不替换工作区额度', () => {
    const draft = memberSettings(user)
    draft.training = 'approval'
    expect(memberPatch(user, draft, '试用结束')).toEqual({
      expected_revision: 'seen', reason: '试用结束', training: { revision: 2, mode: 'approval' },
    })
    expect(() => memberPatch({ ...user, gpu_access_managed: true }, draft, '试用结束')).toThrow(/刷新/)
    expect(() => memberPatch({ ...user, training_access: undefined }, draft, '试用结束')).toThrow(/刷新/)
  })

  it('独立训练权限并发变更需要重新查看', () => {
    const draft = memberSettings(user)
    draft.limits.gpu_standard = '2'
    const latest: AdminUser = { ...user, training_access: { enabled: false, mode: 'disabled', revision: 3 } }
    const { changes, merged } = compareEdits(user, latest, draft)
    expect(merged).toBeUndefined()
    expect(changes).toContain('独立训练权限已变更')
  })
})
