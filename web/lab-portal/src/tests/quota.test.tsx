import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { QuotaGrid } from '../components/QuotaGrid'
import type { UsageView } from '../api/types'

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
  effective: { ...usage, cpu_millicores: 300, memory_bytes: 1536 * 1024 * 1024, gpu_standard: 0 },
  usage_source: 'ledger',
  over_budget: true,
}

describe('额度用量条', () => {
  it('已用 + 启动中预留 + 剩余用进度条表达，0/未配置不画成 0 可用', () => {
    render(<QuotaGrid view={view} />)
    // CPU 与内存有上限，画进度条；GPU/scratch 为 0，不画条。
    expect(screen.getAllByRole("img", { name: /已用与启动中预留/ }).length).toBe(3)
    expect(screen.getAllByText('未开放').length).toBeGreaterThan(0)
    expect(screen.getAllByText('未配置').length).toBeGreaterThan(0)
    expect(screen.getAllByText('本试点未开放').length).toBeGreaterThan(0)
    expect(screen.getByText('已超出额度')).toBeInTheDocument()
  })

  it('未知用量显示待采集而不是 0 或空进度条', () => {
    render(
      <QuotaGrid
        view={{
          ...view,
          usage: { ...usage, cpu_millicores: null, memory_bytes: null, gpu_standard: null, gpu_premium: null, workspaces: null, scratch_bytes: null, home_bytes: null },
          reserved: { ...usage, cpu_millicores: null, memory_bytes: null },
          effective: { ...usage, cpu_millicores: null, memory_bytes: null },
          usage_source: 'unknown',
        }}
      />,
    )
    expect(screen.getByText('实时用量未知')).toBeInTheDocument()
    expect(screen.getAllByRole('img', { name: /待采集/ }).length).toBeGreaterThan(0)
  })
})
