import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'

// Fixtures now include published templates. Supply actual empty and unavailable catalogs separately.
const catalog = vi.hoisted(() => vi.fn())
vi.mock(import('../api/fixtures'), async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    createFixtureApi: (...args) => ({
      ...actual.createFixtureApi(...args),
      listWorkspaceImages: catalog,
    }),
  }
})

beforeEach(() => {
  catalog.mockReset().mockResolvedValue({ items: [] })
  clearPreviewMode()
  window.sessionStorage.clear()
})

describe('环境目录空状态与需求表单', () => {
  it('管理员预览环境列表不会读取真实服务', async () => {
    const network = vi.fn(async () => new Response('{"items":[]}', { status: 200 }))
    vi.stubGlobal('fetch', network)
    try {
      window.history.replaceState({}, '', '/lab/admin/environments?mode=fixture&persona=admin')
      render(<App />)
      expect(await screen.findByRole('heading', { name: '环境与版本', level: 1 })).toBeVisible()
      await screen.findByText('还没有环境')
      expect(screen.getByRole('button', { name: '新建环境' })).toBeDisabled()
      expect(network).not.toHaveBeenCalled()
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('无发布目录时显示真实空状态和申请入口，不展示规划镜像', async () => {
    window.history.replaceState({}, '', '/lab/environments?mode=fixture&persona=basic')
    render(<App />)
    expect(await screen.findByRole('heading', { name: '环境目录' })).toBeInTheDocument()
    expect(await screen.findByText('暂无可用的基础环境')).toBeInTheDocument()
    expect(screen.queryByText('环境目录暂不可用')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: '申请新环境' })).toBeInTheDocument()
    expect(screen.queryByText('cpu-dev')).not.toBeInTheDocument()
    expect(screen.queryByText('pytorch-gpu')).not.toBeInTheDocument()
  })

  it('目录未接入时与空目录区分', async () => {
    catalog.mockResolvedValue(null)
    window.history.replaceState({}, '', '/lab/environments?mode=fixture&persona=basic')
    render(<App />)
    expect(await screen.findByText('环境目录暂不可用')).toBeInTheDocument()
    expect(screen.queryByText('暂无可用的基础环境')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: '申请新环境' })).toBeInTheDocument()
  })

  it('需求提交待接入时保留表单输入', async () => {
    window.history.replaceState({}, '', '/lab/environments/request?mode=fixture&persona=basic')
    render(<App />)
    expect(await screen.findByRole('heading', { name: '申请新环境或升级' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText(/参考基础环境/)).toBeEnabled())
    fireEvent.change(screen.getByLabelText(/用途/), { target: { value: '训练环境' } })
    fireEvent.change(screen.getByLabelText(/软件与版本/), { target: { value: 'pytorch 2.6' } })
    fireEvent.change(screen.getByLabelText(/参考基础环境/), { target: { value: 'cpu-dev' } })
    fireEvent.click(screen.getByRole('button', { name: '提交需求' }))
    expect(await screen.findByText(/当前为演示模式，内容已保留，未提交/)).toBeInTheDocument()
    expect((screen.getByLabelText(/用途/) as HTMLInputElement).value).toBe('训练环境')
  })
})
