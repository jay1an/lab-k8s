import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'

function enter(url: string) {
  window.history.replaceState(null, '', url)
}

beforeEach(() => {
  clearPreviewMode()
  window.sessionStorage.clear()
})

describe('集群资源页面', () => {
  it('显示计算汇总、全部节点与逐卡硬件信息', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=fresh')
    render(<App />)

    expect(await screen.findByRole('heading', { name: '集群资源' })).toBeInTheDocument()
    expect(await screen.findByText('计算节点汇总')).toBeInTheDocument()
    expect(screen.getByText('2 个')).toBeInTheDocument()
    expect(screen.getAllByText('4 张').length).toBeGreaterThan(0)

    expect(screen.getByText('compute-demo-01')).toBeInTheDocument()
    expect(screen.getByText('compute-demo-02')).toBeInTheDocument()
    expect(screen.getByText('control-demo-01')).toBeInTheDocument()
    expect(screen.getAllByText(/不接收普通工作区/).length).toBeGreaterThan(0)

    const node = screen.getByText('compute-demo-02').closest('.node-card') as HTMLElement
    fireEvent.click(within(node).getByRole('button', { name: '展开逐卡详情' }))

    expect(within(node).getByText('NVIDIA A100-SXM4-80GB')).toBeInTheDocument()
    expect(within(node).getAllByText('80 GiB').length).toBeGreaterThan(0)
    expect(within(node).queryByText('64 GiB')).not.toBeInTheDocument()
    // 0% 利用率但已分配的卡仍显示为已分配
    expect(within(node).getAllByText('已分配').length).toBeGreaterThan(0)
    expect(within(node).getAllByText('0%').length).toBeGreaterThan(0)
    expect(within(node).getByText('标准')).toBeInTheDocument()
    expect(within(node).getByText('高性能')).toBeInTheDocument()
  })

  it('按角色筛选只保留控制节点', async () => {
    enter('/lab/resources?mode=fixture&persona=basic')
    render(<App />)

    await screen.findByText('compute-demo-01')
    fireEvent.change(screen.getByLabelText('角色'), { target: { value: 'control' } })
    expect(screen.queryByText('compute-demo-01')).not.toBeInTheDocument()
    expect(screen.getByText('control-demo-01')).toBeInTheDocument()
  })

  it('部分来源故障时不把健康节点的用量当成完整汇总', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=degraded')
    render(<App />)

    expect(await screen.findByText('部分数据不可用')).toBeInTheDocument()
    expect(await screen.findByText('计算节点汇总')).toBeInTheDocument()
    expect(screen.getAllByText('数据过期').length).toBeGreaterThan(0)
    expect(screen.getAllByText('暂不可用').length).toBeGreaterThan(0)
    const summary = screen.getByText('计算节点汇总').closest('.panel') as HTMLElement
    expect(within(summary).getAllByText('未知').length).toBeGreaterThan(0)
  })

  it('分配数据未知时不显示 0 或看似完整的余量', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=unknown')
    render(<App />)

    expect(await screen.findByText('计算节点汇总')).toBeInTheDocument()
    const node = screen.getByText('compute-demo-01').closest('.node-card') as HTMLElement
    expect(within(node).getAllByText('未知').length).toBeGreaterThan(0)
    expect(within(node).queryByText('0 张')).not.toBeInTheDocument()
  })
})
