import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'

function enter(url: string) {
  window.history.replaceState(null, '', url)
}

beforeEach(() => {
  clearPreviewMode()
  window.sessionStorage.clear()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('中文界面与权限', () => {
  it('使用中文导航、中文演示横幅，且普通成员没有管理入口', async () => {
    enter('/lab/?mode=fixture&persona=basic')
    render(<App />)

    expect(await screen.findByRole('heading', { name: '总览' })).toBeInTheDocument()
    expect(screen.getByText('演示模式：合成数据。')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: '集群资源' }).length).toBeGreaterThan(0)
    expect(screen.getAllByRole('link', { name: '我的工作区' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: '我的申请' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '审批' })).not.toBeInTheDocument()
    expect(screen.queryByText('平台管理员')).not.toBeInTheDocument()
  })

  it('首次登录只展示真实开通进度、账号和可用操作', async () => {
    enter('/lab/?mode=fixture&persona=onboarding')
    render(<App />)

    expect(await screen.findByRole('heading', { name: '等待管理员开通开发环境' })).toBeVisible()
    expect(screen.getByRole('button', { name: '复制账号' })).toBeVisible()
    expect(screen.getByRole('button', { name: '刷新状态' })).toBeVisible()
    expect(screen.queryByRole('link', { name: '我的工作区' })).toBeNull()
    expect(screen.queryByRole('link', { name: '模板' })).toBeNull()
    expect(screen.queryByRole('link', { name: '个人磁盘' })).toBeNull()
    expect(screen.queryByRole('link', { name: '新建工作区' })).toBeNull()
    expect(screen.queryByText('未知')).toBeNull()
    expect(screen.queryByRole('heading', { name: '额度' })).toBeNull()
  })

  it('Scratch 不再作为额度业务入口显示', async () => {
    enter('/lab/?mode=fixture&persona=basic')
    render(<App />)
    await screen.findByText('额度')
    expect(screen.queryByText(/本地临时存储|SCRATCH|Scratch/)).not.toBeInTheDocument()
    expect(screen.queryByText('0 B 可用')).not.toBeInTheDocument()
  })

  it('额度较高也不展示等级、全池承诺或管理入口', async () => {
    enter('/lab/?mode=fixture&persona=advanced')
    render(<App />)

    expect(await screen.findByText('多种计算资源')).toBeInTheDocument()
    expect(screen.queryByText(/全池|高级成员|基础成员/)).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '审批' })).not.toBeInTheDocument()
  })

  it('管理员看到管理导航，并禁止审批自己的申请', async () => {
    enter('/lab/admin/approvals?mode=fixture&persona=admin')
    render(<App />)

    expect(await screen.findByRole('link', { name: '审批' })).toBeInTheDocument()
    expect(await screen.findByText('你的申请')).toBeInTheDocument()
    const reviewButtons = screen.getAllByRole('button', { name: '审批' }) as HTMLButtonElement[]
    expect(reviewButtons.filter((button) => button.disabled)).toHaveLength(1)
  })

  it('演示模式与角色在页面导航和刷新后保持', async () => {
    enter('/lab/?mode=fixture&persona=gpu')
    const first = render(<App />)
    expect(await screen.findByRole('heading', { name: '总览' })).toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('link', { name: '我的工作区' })[0]!)
    expect(await screen.findByRole('heading', { name: '我的工作区' })).toBeInTheDocument()
    expect(screen.getByText('演示模式：合成数据。')).toBeInTheDocument()
    first.unmount()

    enter('/lab/workspaces')
    render(<App />)
    expect(await screen.findByText('演示模式：合成数据。')).toBeInTheDocument()
    expect(screen.getAllByText('GPU 工作区').length).toBeGreaterThan(0)
  })
})

describe('live 失败处理', () => {
  it('接口不可用时显示中文错误，绝不回退演示数据', async () => {
    enter('/lab/')
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    )
    render(<App />)

    expect(await screen.findByText('无法连接门户')).toBeVisible()
    expect(screen.getByText(/请检查实验室网络或 Tailscale 连接/)).toBeVisible()
    expect(screen.getByText('技术详情').closest('details')).not.toHaveAttribute('open')
    expect(screen.queryByText(/Lab API/)).toBeNull()
    expect(screen.queryByText('演示模式：合成数据。')).not.toBeInTheDocument()
    expect(screen.queryByText('Demo basic')).not.toBeInTheDocument()
  })
})
