import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { AccountBudget } from '../components/AccountBudget'
import type { Me, UsageView } from '../api/types'
import sample from '../fixtures/me/me-basic.json'
import { workspaceGrant } from './workspaceGrant'

const usage = {
  cpu_millicores: 500,
  memory_bytes: 2 * 1024 * 1024 * 1024,
  gpu_standard: 0,
  gpu_premium: 0,
  workspaces: 1,
  scratch_bytes: 0,
  home_bytes: 0,
}

const view: UsageView = {
  limits: {
    cpu_millicores: 1000,
    memory_bytes: 4 * 1024 * 1024 * 1024,
    gpu_standard: 0,
    gpu_premium: null,
    max_workspaces: 2,
    scratch_bytes: 0,
    home_bytes: null,
  },
  usage,
  reserved: { ...usage, cpu_millicores: 200, memory_bytes: 512 * 1024 * 1024 },
  effective: { ...usage, workspaces: 0, cpu_millicores: 300, memory_bytes: 1536 * 1024 * 1024, gpu_standard: 0 },
  usage_source: 'ledger',
  over_budget: true,
}

function account() {
  const me = structuredClone(sample) as unknown as Me
  me.usage = structuredClone(view)
  return me
}

function budget(me: Me, waiting = false, releasing = false) {
  return (
    <MemoryRouter>
      <AccountBudget me={me} waiting={waiting} releasing={releasing} />
    </MemoryRouter>
  )
}

describe('总览额度', () => {
  it('区分已用、预留、剩余、未开放与未配置', () => {
    const me = account()
    me.pools.find((p) => p.id === 'gpu-standard')!.open = false
    me.pools.find((p) => p.id === 'gpu-premium')!.open = true
    render(budget(me))
    expect(screen.getAllByRole('img', { name: /已用/ })).toHaveLength(3)
    const cpu = screen.getByRole('img', { name: 'CPU，已用 0.5 核，预留 0.2 核，剩余 0.3 核' })
    expect(cpu.firstElementChild).toHaveStyle({ width: '50%' })
    expect(cpu.lastElementChild).toHaveStyle({ width: '20%' })
    expect(screen.getByText('含预留 0.2 核')).toBeVisible()
    expect(screen.getByText('含预留 512.0 MiB')).toBeVisible()
    expect(screen.getByText('含预留 1 个')).toBeVisible()
    expect(screen.getByText('未开放')).toBeVisible()
    expect(screen.getByText('未配置')).toBeVisible()
    expect(screen.getByText('已超出额度')).toBeVisible()
    expect(screen.getByRole('link', { name: '申请资源' })).toHaveAttribute(
      'href',
      '/requests/new?pool=gpu-standard',
    )
  })

  it('用量未知时保留状态，既不显示零也不绘制空进度条', () => {
    const me = account()
    me.usage.usage_source = 'unknown'
    me.usage.usage = { cpu_millicores: null, memory_bytes: null }
    me.usage.reserved = { cpu_millicores: null, memory_bytes: null }
    me.usage.effective = { cpu_millicores: null, memory_bytes: null }
    render(budget(me))
    expect(screen.getByText('用量暂不可用')).toBeVisible()
    expect(screen.getAllByText('未知')).toHaveLength(4)
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.queryByText(/^0 /)).toBeNull()
  })

  it('混合用量只画已知行，超额仍显示实际占用，进度条不越界', () => {
    const me = account()
    me.usage.usage_source = 'mixed'
    me.usage.reserved.memory_bytes = null
    me.usage.usage.cpu_millicores = 1200
    me.usage.effective.cpu_millicores = -400
    render(budget(me, false, true))
    expect(screen.getByText('部分用量仍在更新')).toBeVisible()
    expect(screen.getByText('正在核对额度…')).toBeVisible()
    expect(screen.queryByRole('img', { name: /^内存/ })).toBeNull()
    expect(screen.getByText('1.4 核')).toBeVisible()
    const cpu = screen.getByRole('img', { name: /^CPU，.*剩余 0 核/ })
    expect(cpu.firstElementChild).toHaveStyle({ width: '100%' })
    expect(cpu.lastElementChild).toHaveStyle({ width: '0%' })
  })

  it('基础额度为零时区分审批、限定授权和临时卡的实际占用', () => {
    const me = account()
    const { rerender } = render(budget(me, true))
    expect(screen.getByText('审批中')).toBeVisible()
    const grant = workspaceGrant({ workspace_id: 'original' })
    me.grants = [grant]
    rerender(budget(me))
    expect(screen.getByText('仅限原工作区')).toBeVisible()
    grant.workspace_id = null
    grant.state = 'SCHEDULED'
    rerender(budget(me))
    expect(screen.getByText('待生效')).toBeVisible()
    grant.state = 'REVOKED'
    rerender(budget(me))
    expect(screen.getByText('需申请')).toBeVisible()
    grant.state = 'ACTIVE'
    rerender(budget(me))
    expect(screen.getByText('已授权')).toBeVisible()
    me.usage.usage.gpu_standard = 1
    rerender(budget(me))
    expect(screen.getByText('占用 1 张')).toBeVisible()
    expect(screen.queryByRole('img', { name: /^标准 GPU/ })).toBeNull()
  })

  it('资源池关闭后，仍展示高性能卡的占用', () => {
    const me = account()
    me.usage.limits.gpu_premium = 2
    me.usage.usage.gpu_premium = 1
    me.usage.effective.gpu_premium = 1
    me.pools.find((p) => p.id === 'gpu-premium')!.open = false
    render(budget(me))
    expect(screen.getByRole('img', { name: /^高性能 GPU，已用 1 张/ })).toBeVisible()
  })
})
