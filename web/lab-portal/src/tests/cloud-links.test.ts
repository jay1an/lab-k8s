import { describe, expect, it } from 'vitest'
import type { Me, StorageAccess } from '../api/types'
import fixture from '../fixtures/me/me-basic.json'
import { cloudDriveConfig } from '../lib/cloudDrive'
import { cloudLinks } from '../lib/storageAccess'

const cloud = cloudDriveConfig()
const storage: StorageAccess = {
  projects: true, cloud_exchange: true, exchange_bytes: 10 * 2 ** 30, datasets: false, models: false,
}
const job = 'f3f37351-c2f5-4b37-9f84-0f9a20448120'

function account(role: Me['subject']['academic_role'] = 'student') {
  const me = structuredClone(fixture) as Me
  me.subject.academic_role = role
  return me
}

describe('网盘入口与当前身份', () => {
  it('个人盘维护时隐藏代码和结果，保留独立实验盘', () => {
    const me = account()
    me.home.status = 'FAILED'
    expect(cloudLinks(cloud, me, storage)).toMatchObject({
      projects: '', results: '', exchange: expect.stringContaining('redirectUrl'),
    })
    me.home.status = 'READY'
    me.home.quota.configured = false
    expect(cloudLinks(cloud, me, storage).jobResults(job)).toBe('')
    me.home.quota.configured = true
    const links = cloudLinks(cloud, me, { ...storage, exchange_bytes: 0, cloud_exchange: false })
    expect(links.exchange).toBe('')
    expect(links.projects).toContain('redirectUrl')
    expect(decodeURIComponent(new URL(links.jobResults(job)).searchParams.get('redirectUrl')!))
      .toBe('/apps/files/files?dir=/训练结果/' + job)
    expect(links.jobResults('../' + job)).toBe('')
  })

  it('失去挂载权限不再借用实验盘的历史默认值', () => {
    const me = account()
    expect(cloudLinks(cloud, me).projects).toBe('')
    expect(cloudLinks(cloud, me, { ...storage, projects: false }).results).toBe('')
    const old = { exchange_bytes: 1024, datasets: true, models: true }
    expect(cloudLinks(cloud, me, old).projects).toBeTruthy()
    expect(cloudLinks(cloud, me, old, false).projects).toBe('')
    expect(cloudLinks(cloud, me, { ...old, cloud_exchange: true }).projects).toBe('')
  })

  it('导师和学生按网盘角色进入归档，工作区有挂载不代表能上传到公共库', () => {
    const teacher = account('teacher')
    const mentor = cloudLinks(cloud, teacher, { ...storage, datasets: true, models: true })
    expect(mentor.review).toBeTruthy()
    expect(mentor.students).toBeTruthy()
    expect(mentor).toMatchObject({ mine: '', library: false, datasets: '', models: '' })
    teacher.subject.is_admin = true
    expect(cloudLinks(cloud, teacher).datasets).toBe(cloud.datasetsUrl)
    expect(cloudLinks(cloud, account(), storage)).toMatchObject({
      review: '', students: '', library: true, models: cloud.modelsUrl,
    })
    expect(cloudLinks(cloud, account('both'))).toMatchObject({
      review: mentor.review, mine: expect.stringContaining('mine'),
    })
  })

  it('切换账号、停用或关闭入口时不保留旧链接', () => {
    const me = account()
    me.subject.status = 'suspended'
    for (const links of [cloudLinks(cloud, me, storage), cloudLinks(cloud, null, storage),
      cloudLinks({ ...cloud, enabled: false }, account('both'), storage)]) {
      expect(links.jobResults(job)).toBe('')
      expect(Object.values(links).filter(v => typeof v === 'string' && v)).toEqual([])
    }
  })
})
