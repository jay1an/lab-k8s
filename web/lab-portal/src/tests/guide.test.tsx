import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../App'

describe('使用指南', () => {
  it('首屏只展开登录和工作区，安装示例按需查看', async () => {
    window.history.replaceState(null, '', '/lab/guide?mode=fixture&persona=basic')
    render(<App />)
    await screen.findByRole('heading', { name: '使用指南' })
    expect(screen.getByRole('link', { name: '使用指南' })).toBeInTheDocument()
    expect(screen.getByText(/同一个实验室账号登录/)).toBeVisible()
    expect(screen.getByRole('link',{name:'个人盘'})).toHaveAttribute('href','/lab/storage')
    expect(screen.getByRole('link',{name:'创建工作区'})).toHaveAttribute('href','/lab/workspaces/new?pool=cpu')
    expect(screen.getByText(/打开终端/)).toBeVisible()
    expect(screen.getByText(/下次启动同一个工作区/)).toBeVisible()
    const example=screen.getByText('pip install boltons==24.0.0')
    expect(example).not.toBeVisible()
    fireEvent.click(screen.getByText('安装 Python 依赖'))
    expect(example).toBeVisible()
    expect(screen.getByRole('button',{name:'复制命令'})).toBeVisible()
    expect(screen.queryByText(/lab train/)).toBeNull()
    expect(screen.queryByText('/exchange')).toBeNull()
    expect(screen.queryByText('试用指南')).toBeNull()
  })
})
