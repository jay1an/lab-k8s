import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { PoolCard } from '../components/HomeCard'
import type { Pool } from '../api/types'

it('shows CPU pool capabilities without GPU rows or a fabricated zero duration', () => {
  const cpu: Pool = { id: 'cpu', display_name: 'CPU 计算资源', open: true,
    requires_approval_for: [], gpu_model: 'none', gpu_count_total: 0,
    gpu_count_allocated: 0, max_lease_seconds: 0 }
  render(<PoolCard pool={cpu} tier="basic" onRequest={() => {}} />)
  expect(screen.queryByText('GPU 型号')).not.toBeInTheDocument()
  expect(screen.queryByText('已分配 / 总数')).not.toBeInTheDocument()
  expect(screen.queryByText('0 秒')).not.toBeInTheDocument()
  expect(screen.getByRole('article').textContent).not.toMatch(/GPU|显卡/)
})
