import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest'
import { TemplateManager } from '../pages/admin/ResourceTemplates'
import { TemplateAssignment } from '../pages/admin/TemplateAssignment'
import { MemberDialog } from '../pages/admin/MemberDialog'
import { StudentSetupPanel } from '../pages/admin/StudentSetupPanel'
import {
  type ResourceTemplate,
  ResourceTemplates,
  templateIssue,
  templateRef,
} from '../api/resourceTemplates'
import { PortalTransport } from '../api/transport'
import type { Services, StudentService } from '../api/studentServices'
import type { StudentProfile } from '../api/studentSetup'
import type { StudentCatalog } from '../api/studentCatalog'
import type { AdminUser } from '../api/types'
import { refreshPortalData } from '../lib/refresh'
import observed from '../fixtures/r13-observed-state.json'
import catalogData from '../../../../services/lab-policy/internal/model/student_access.json'

const api = vi.hoisted(() => ({
  resourceTemplates: { list: vi.fn(), save: vi.fn(), archive: vi.fn() },
  adminCreateMember: vi.fn(),
  adminUpdateUser: vi.fn(),
  adminStudentSetup: vi.fn(),
  adminEnrollStudent: vi.fn(),
}))
vi.mock('../portal/PortalProvider', () => ({ usePortal: () => ({ api }) }))

const catalog = catalogData as StudentCatalog
const mentor = { key: 'a'.repeat(64), display_name: '', username: 'mentor' }
const services: Services = { catalog, advisors_available: true, advisors: [mentor], students: [] }
const profiles: StudentProfile[] = [{ key: 'starter', cores: 2, memory_gib: 8, workspaces: 1, home_gib: 20 }]
const template: ResourceTemplate = {
  id: '77777777-1111-4000-8000-000000000020',
  revision: 2,
  name: '视觉组',
  cores: 8,
  memory_gib: 32,
  home_gib: 50,
  workspaces: 2,
  monthly_credits: 45,
  gpus: 2,
  training: '',
}
const ref = templateRef(template)
const user = observed.admin_users.find((u) => u.subject.username === 'r8-member') as AdminUser
const member: AdminUser = {
  ...user,
  settings_revision: 'approved',
  gpu_access_managed: true,
  monthly_credits: 30,
  limits: { ...user.limits, home_bytes: 60 * 2 ** 30 },
  home: {
    ...user.home,
    quota: { ...user.home.quota, hard_limit_bytes: 60 * 2 ** 30, requested_bytes: 80 * 2 ** 30 },
  },
}
const student: StudentService = {
  id: 'a',
  username: user.subject.username,
  stage: 'ready',
  compute: true,
  busy: false,
  storage_busy: false,
  observed: { training: true, exchange: false, projects: true, advisors: [] },
  settings: { gpus: 0, training: 'approval', exchange: false, projects: true, advisors: [] },
  revision: 9,
}

beforeEach(() => {
  vi.resetAllMocks()
  api.resourceTemplates.list.mockResolvedValue([template])
  api.adminUpdateUser.mockResolvedValue(member)
})
afterEach(cleanup)
const change = (input: HTMLElement, value: string) => fireEvent.change(input, { target: { value } })
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

describe('管理员资源模板', () => {
  it('校验整数范围、模板名称和用卡组合，拒绝重复或过期的服务端响应', async () => {
    expect(templateIssue(template)).toBeUndefined()
    for (const patch of [
      { training: 'single' as const },
      { memory_gib: 0 },
      { workspaces: 1.5 },
      { name: 'a\u200bb' },
      { monthly_credits: -1 },
    ]) {
      expect(templateIssue({ ...template, ...patch })).toBeTruthy()
    }
    const http = new PortalTransport()
    const request = vi
      .spyOn(http, 'request')
      .mockResolvedValueOnce({ items: [template, template] })
      .mockResolvedValueOnce(template)
    const client = new ResourceTemplates(http)
    await expect(client.list()).rejects.toThrow()
    const { id, revision, ...spec } = template
    await expect(client.save(ref, spec, 'test')).rejects.toThrow()
    expect(request).toHaveBeenLastCalledWith('PUT', '/admin/resource-templates/' + id, {
      body: { expected_revision: revision, spec },
      idempotencyKey: 'test',
    })
  })

  it('编辑可将每月积分明确改为零，留空时不能保存，停用时须确认原版本', async () => {
    render(<TemplateManager profiles={profiles} catalog={catalog} />)
    click('资源模板')
    fireEvent.click(await screen.findByRole('button', { name: '编辑 视觉组' }))
    change(screen.getByLabelText(/每月 GPU 积分/), '')
    click('保存模板')
    expect(api.resourceTemplates.save).not.toHaveBeenCalled()
    change(screen.getByLabelText(/每月 GPU 积分/), '0')
    click('保存模板')
    await screen.findByText(/已保存「视觉组」/)
    expect(api.resourceTemplates.save).toHaveBeenCalledWith(
      ref,
      expect.objectContaining({ monthly_credits: 0, gpus: 2, training: '' }),
      expect.any(String),
    )
    fireEvent.click(await screen.findByRole('button', { name: '停用 视觉组' }))
    expect(api.resourceTemplates.archive).not.toHaveBeenCalled()
    click('确认停用')
    await screen.findByText(/已停用「视觉组」/)
    expect(api.resourceTemplates.archive).toHaveBeenCalledWith(ref, expect.any(String))
  })

  it('建号时保留已选导师和目录，按模板带入显卡，也可以单独调整', async () => {
    const complete = vi.fn()
    api.adminCreateMember.mockResolvedValue({})
    render(
      <MemberDialog
        profiles={profiles}
        services={services}
        close={vi.fn()}
        refresh={vi.fn()}
        complete={complete}
      />,
    )
    await screen.findByRole('option', { name: template.name })
    change(screen.getByLabelText('账号'), 'test-cpu')
    change(screen.getByLabelText('初始密码'), 'test-only')
    change(screen.getByLabelText(/指导老师/), mentor.key)
    fireEvent.click(screen.getByLabelText('网盘项目目录'))
    change(screen.getByLabelText(/资源模板/), template.id)
    expect(screen.getByLabelText(/GPU 权限/)).toHaveValue('2')
    change(screen.getByLabelText(/GPU 权限/), 'approval')
    click('创建账号')
    await waitFor(() => expect(complete).toHaveBeenCalled())
    expect(api.adminCreateMember).toHaveBeenCalledWith(
      expect.objectContaining({
        profile: 'custom',
        template: ref,
        services: { advisors: [mentor.key], gpus: 0, training: 'approval', projects: true, exchange: false },
      }),
      'test-only',
    )
  })

  it('模板更新后需要重新选择，不在后台更换版本', async () => {
    render(
      <MemberDialog
        profiles={profiles}
        services={services}
        close={vi.fn()}
        refresh={vi.fn()}
        complete={vi.fn()}
      />,
    )
    await screen.findByRole('option', { name: template.name })
    change(screen.getByLabelText(/资源模板/), template.id)
    api.resourceTemplates.list.mockResolvedValueOnce([{ ...template, revision: 3 }])
    act(refreshPortalData)
    await screen.findByText('模板已变更，请重新选择')
    expect(screen.getByRole('button', { name: '创建账号' })).toBeDisabled()
    expect(api.adminCreateMember).not.toHaveBeenCalled()
  })

  it.each([false, true])('保留较大的扩容目标，只有显式确认才附加 GPU 设置 %s', async (apply) => {
    const saved = vi.fn()
    render(
      <TemplateAssignment
        user={member}
        student={student}
        unavailable={false}
        close={vi.fn()}
        saved={saved}
      />,
    )
    await screen.findByText(template.name)
    change(screen.getByLabelText('资源模板'), template.id + ':2')
    expect(screen.getByText(/保留原容量/)).toBeVisible()
    expect(screen.getAllByRole('cell', { name: '80' })).toHaveLength(2)
    const toggle = screen.getByLabelText(/同时更新 GPU 权限/)
    expect(toggle).not.toBeChecked()
    if (apply) fireEvent.click(toggle)
    change(screen.getByLabelText(/变更原因/), '开始项目')
    click('确认套用')
    await waitFor(() => expect(saved).toHaveBeenCalled())
    expect(api.adminUpdateUser).toHaveBeenCalledWith(
      member.subject.coder_user_id,
      {
        reason: '开始项目',
        expected_revision: 'approved',
        template: { ...ref, apply_gpu: apply, ...(apply ? { service_revision: 9 } : {}) },
      },
      expect.any(String),
    )
  })

  it('单独配置的账号保留较大的既有个人盘，没有同步 GPU 的勾选框', async () => {
    const account = {
      ...member,
      gpu_access_managed: false,
      limits: { ...member.limits, home_bytes: 100 * 2 ** 30 },
    }
    render(<TemplateAssignment user={account} unavailable={false} close={vi.fn()} saved={vi.fn()} />)
    await screen.findByText(template.name)
    change(screen.getByLabelText('资源模板'), template.id + ':2')
    expect(screen.getAllByRole('cell', { name: '100' })).toHaveLength(2)
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
  })

  it('首次开通只提交选中的配置版本，保留原权限', async () => {
    api.adminStudentSetup.mockResolvedValue({ stage: 'available', options: profiles })
    api.adminEnrollStudent.mockResolvedValue({ stage: 'storage', profile: 'custom', template: ref })
    render(
      <StudentSetupPanel
        user={{ ...member, home: { ...user.home, status: 'NOT_CONFIGURED' } }}
        unavailable={false}
      />,
    )
    fireEvent.click(await screen.findByText(template.name))
    click('开通开发环境')
    expect(screen.getByText(/GPU 权限请另行设置/)).toBeVisible()
    click('确认开通')
    await screen.findByText(/正在开通/)
    expect(api.adminEnrollStudent).toHaveBeenCalledWith(
      member.subject.coder_user_id,
      member.subject.username,
      'custom',
      expect.any(String),
      ref,
    )
  })
})
