import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it } from 'vitest'
import App from '../App'
import { clearPreviewMode } from '../api'
import { gpuPermissionLabel, gpuPresence } from '../pages/ResourcesPage'
import { resourceSnapshot } from '../api/resources-fixtures'
import type { ResourceNode } from '../api/resources-types'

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
    expect(screen.getAllByText('GPU 型号（已登记）').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/× \d+/).length).toBeGreaterThan(0)

    expect(screen.getByText('compute-demo-01')).toBeInTheDocument()
    expect(screen.getByText('compute-demo-02')).toBeInTheDocument()
    const control = screen.getByText('control-demo-01')
    expect(control.closest('.machine-others')).not.toHaveAttribute('open')
    fireEvent.click(screen.getByText(/其他节点（/))
    expect(control).toBeVisible()
    expect(screen.getAllByText(/不接收普通工作区/).length).toBeGreaterThan(0)

    const node = screen.getByText('compute-demo-02').closest('.node-card') as HTMLElement
    fireEvent.click(within(node).getByRole('button', { name: '展开逐卡详情' }))

    expect(within(node).getByText('NVIDIA A100-SXM4-80GB')).toBeInTheDocument()
    expect(within(node).getAllByText(/80 GiB/).length).toBeGreaterThan(0)
    expect(within(node).queryByText('64 GiB')).not.toBeInTheDocument()
    // 0% 利用率但已分配的卡仍显示为已分配
    expect(within(node).getAllByText('已分配').length).toBeGreaterThan(0)
    expect(within(node).getAllByText(/0%/).length).toBeGreaterThan(0)
    expect(within(node).getByText('标准')).toBeInTheDocument()
    expect(within(node).getByText('高性能')).toBeInTheDocument()
  })

  it('按角色筛选只保留控制节点', async () => {
    enter('/lab/resources?mode=fixture&persona=basic')
    render(<App />)

    await screen.findByText('compute-demo-01')
    fireEvent.change(screen.getByLabelText('角色'), { target: { value: 'control' } })
    expect(screen.queryByText('compute-demo-01')).not.toBeInTheDocument()
    expect(screen.getByText('control-demo-01')).toBeVisible()
  })

  it('部分来源故障时不把健康节点的用量当成完整汇总', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=degraded')
    render(<App />)

    expect(await screen.findByText(/部分数据(暂不可用|不可用)/)).toBeInTheDocument()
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
    expect(within(node).getAllByText('待采集').length).toBeGreaterThan(0)
    expect(within(node).queryByText('0 张')).not.toBeInTheDocument()
  })

  it('无 GPU 节点不渲染 GPU 区，未知 GPU 不把 CPU/内存标成过期', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=fresh')
    render(<App />)
    const control = (await screen.findByText('control-demo-01')).closest('.node-card') as HTMLElement
    expect(within(control).queryByText('GPU')).not.toBeInTheDocument()
    expect(within(control).queryByText('GPU 逐卡')).not.toBeInTheDocument()
    expect(within(control).queryByRole('button', { name: '展开逐卡详情' })).not.toBeInTheDocument()
  })

  it('显示逐卡工作区归属与 GPU 资源池', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=fresh')
    render(<App />)
    const node = (await screen.findByText('compute-demo-01')).closest('.node-card') as HTMLElement
    fireEvent.click(within(node).getByRole('button', { name: '展开逐卡详情' }))
    expect(await screen.findByText(/工作区：demo-training/)).toBeInTheDocument()
    expect(screen.getByText(/GPU 资源池/)).toBeInTheDocument()
    expect(screen.queryByText(/权限标签/)).not.toBeInTheDocument()
  })

  it('不同 GPU 型号分别汇总，不硬编码单一型号', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=fresh')
    render(<App />)
    expect(await screen.findByText(/NVIDIA T4 × \d+/)).toBeInTheDocument()
    expect(screen.getByText(/NVIDIA A100-SXM4-80GB × \d+/)).toBeInTheDocument()
    // 全局已分配/余量只出现一次，不在每个型号卡片重复。
    expect(screen.getAllByText(/已分配 3 · 按分配余量 1/).length).toBe(1)
  })

  it('GPU 资源池缺失显示未分类，未知采集显示未知', () => {
    expect(gpuPermissionLabel(null, true)).toBe('未分类')
    expect(gpuPermissionLabel('', true)).toBe('未分类')
    expect(gpuPermissionLabel('standard', true)).toBe('standard')
    expect(gpuPermissionLabel(null, false)).toBe('未知')
  })

  it('真实无 GPU 控制节点形状识别为 none，计算节点同形状仍为 unknown', () => {
    const snapshot = resourceSnapshot('fresh', Date.now())
    const control = snapshot.nodes.find((node) => node.role === 'control')!
    const compute = snapshot.nodes.find((node) => node.role === 'compute')!
    const shape = (node: ResourceNode): ResourceNode => ({
      ...node,
      physical_gpu_count: null,
      gpu_devices: [],
      gpu_devices_complete: false,
      capacity: { ...node.capacity, gpu_cards: 0 },
      allocatable: { ...node.allocatable, gpu_cards: 0 },
      sources: {
        ...node.sources,
        gpu_telemetry: { ...node.sources.gpu_telemetry, status: 'unknown', observed_at: null, fresh_until: null, reason_code: 'not_collected' },
      },
    })
    expect(gpuPresence(shape(control), 'fresh', 'unknown')).toBe('none')
    expect(gpuPresence(shape(compute), 'fresh', 'unknown')).toBe('unknown')
    expect(gpuPresence({ ...control, physical_gpu_count: 0 }, 'fresh', 'unknown')).toBe('none')
  })

  it('调度分配与实测用量分开表达，0% 不当作可分配', async () => {
    enter('/lab/resources?mode=fixture&persona=basic&scenario=fresh')
    render(<App />)
    const node = (await screen.findByText('compute-demo-01')).closest('.node-card') as HTMLElement
    expect(within(node).getAllByText(/调度分配/).length).toBeGreaterThan(0)
    expect(within(node).getAllByText(/实测用量/).length).toBeGreaterThan(0)
    fireEvent.click(within(node).getByRole('button', { name: '展开逐卡详情' }))
    expect(within(node).getAllByText(/0%/).length).toBeGreaterThan(0)
    expect(within(node).getAllByText('已分配').length).toBeGreaterThan(0)
  })
})
