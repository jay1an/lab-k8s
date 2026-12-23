import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'

function enter(url: string) {
  window.history.replaceState(null, '', url)
}

beforeEach(() => {
  clearPreviewMode()
  window.sessionStorage.clear()
})

describe('我的工作区与连接入口', () => {
  it('列出本人工作区，并按服务端状态提供六种连接', async () => {
    enter('/lab/workspaces?mode=fixture&persona=basic')
    render(<App />)

    expect(await screen.findByRole('heading', { name: '我的工作区' })).toBeInTheDocument()
    const running = (await screen.findByText('demo-training')).closest('.workspace-card') as HTMLElement
    expect(within(running).getByText('运行中')).toBeInTheDocument()
    expect(within(running).queryByText('资源配置')).not.toBeInTheDocument()
    expect(within(running).queryByText('已分配')).not.toBeInTheDocument()
    expect(within(running).queryByText('运行用量')).not.toBeInTheDocument()
    expect(within(running).queryByText('连接服务在线')).not.toBeInTheDocument()
    expect(running.querySelector('.workspace-gpu-lease p')!.textContent).toContain('临时 1 张')
    expect(within(running).getByText(/请及时保存进度/)).toBeInTheDocument()
    expect(screen.queryByText(/连接服务负责工作区终端/)).not.toBeInTheDocument()
    expect(screen.getByText('demo-paused')).toBeInTheDocument()
    expect(screen.getByText('demo-starting')).toBeInTheDocument()

    fireEvent.click(within(running).getByRole('button', { name: '查看连接方式' }))
    expect(await within(running).findByText('网页终端')).toBeInTheDocument()

    expect(within(running).getByText('连接服务在线')).toBeInTheDocument()
    expect(await within(running).findByText('运行用量')).toBeInTheDocument()
    const list = within(running).getByRole('list')
    expect(within(list).getAllByRole('listitem')).toHaveLength(6)
    const openLinks = within(running).getAllByRole('link', { name: '打开' })
    expect(openLinks.length).toBeGreaterThan(0)
    expect(openLinks[0]).toHaveAttribute('target', '_blank')
    expect(within(running).getAllByText('未配置').length).toBeGreaterThan(0)
    expect(within(running).getAllByRole('link', { name: '前往 Coder 连接' }).length).toBeGreaterThan(0)
    expect(within(running).getByRole('button', { name: '复制 SSH 命令' })).toBeInTheDocument()
    expect(within(running).queryByText('连接成功')).not.toBeInTheDocument()
    expect(within(running).queryByText('已连接')).not.toBeInTheDocument()
  })

  it('停止的工作区不提供可点击的启动或连接假状态', async () => {
    enter('/lab/workspaces?mode=fixture&persona=basic')
    render(<App />)

    const paused = (await screen.findByText('demo-paused')).closest('.workspace-card') as HTMLElement
    fireEvent.click(within(paused).getByRole('button', { name: '查看连接方式' }))
    expect(await within(paused).findByText(/工作区已停止，启动后可连接/)).toBeInTheDocument()
    expect(within(paused).queryByRole('link', { name: '打开' })).not.toBeInTheDocument()
    expect(within(paused).queryByRole('button', { name: /启动/ })).not.toBeInTheDocument()
    expect(within(paused).queryByRole('list')).not.toBeInTheDocument()
    expect(within(paused).queryByRole('button', { name: '复制 SSH 命令' })).not.toBeInTheDocument()
  })

  it('SSH 只复制命令并提示已复制，不声称已连接', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    enter('/lab/workspaces?mode=fixture&persona=basic')
    render(<App />)

    const running = (await screen.findByText('demo-training')).closest('.workspace-card') as HTMLElement
    fireEvent.click(within(running).getByRole('button', { name: '查看连接方式' }))
    const copy = await within(running).findByRole('button', { name: '复制 SSH 命令' })
    fireEvent.click(copy)
    expect(writeText).toHaveBeenCalledWith('coder ssh demo-training')
    expect(await within(running).findByText('命令已复制')).toBeInTheDocument()
    expect(within(running).queryByText('连接成功')).not.toBeInTheDocument()
    expect(within(running).queryByText('已连接')).not.toBeInTheDocument()
  })

  it('恶意 href 被拦截，不渲染为可点击链接', async () => {
    enter('/lab/workspaces?mode=fixture&persona=basic&scenario=unsafe')
    render(<App />)

    const running = (await screen.findByText('demo-training')).closest('.workspace-card') as HTMLElement
    fireEvent.click(within(running).getByRole('button', { name: '查看连接方式' }))
    expect(await within(running).findAllByText('链接校验未通过，已阻止打开。')).toHaveLength(2)

    const anchors = Array.from(running.querySelectorAll('a'))
    expect(anchors.some((anchor) => anchor.getAttribute('href')?.startsWith('javascript:'))).toBe(false)
    expect(anchors.some((anchor) => anchor.getAttribute('href')?.includes('evil.example.invalid'))).toBe(false)
  })
})
