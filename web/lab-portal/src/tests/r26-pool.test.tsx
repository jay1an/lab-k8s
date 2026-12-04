import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { PoolCard } from '../components/HomeCard'
import type { Pool } from '../api/types'

function pool(partial: Partial<Pool>): Pool {
  return { id: 'cpu', display_name: 'CPU', open: true, requires_approval_for: [],
    gpu_model: 'none', gpu_count_total: 0, gpu_count_allocated: 0, max_lease_seconds: 0, ...partial } as Pool
}

it('CPU pool hides GPU rows and zero lease, shows CPU/memory capability', () => {
  render(<PoolCard pool={pool({})} tier="basic" onRequest={() => {}} />)
  expect(screen.getByText(/CPU \/ 内存资源/)).toBeInTheDocument()
  expect(screen.queryByText('GPU 型号')).not.toBeInTheDocument()
  expect(screen.queryByText('已分配 / 总数')).not.toBeInTheDocument()
  expect(screen.queryByText('0 秒')).not.toBeInTheDocument()
  expect(screen.queryByText('最长租期')).not.toBeInTheDocument()
})

it('CPU pool links to the verified Coder template entry as 创建工作区', () => {
  render(<PoolCard pool={pool({})} tier="basic" onRequest={() => {}} cpuCreateHref="/templates" />)
  const link = screen.getByRole('link', { name: '创建工作区' })
  expect(link).toHaveAttribute('href', '/templates')
  expect(screen.getByText(/额度内直接创建，无需审批/)).toBeInTheDocument()
})


it('GPU pool keeps model/count and a positive lease, hides an unset/zero lease', () => {
  const { rerender } = render(<PoolCard pool={pool({ id: 'gpu-standard', gpu_model: 'Tesla T4',
    gpu_count_total: 2, gpu_count_allocated: 1, max_lease_seconds: 3600 })} tier="basic" onRequest={() => {}} />)
  expect(screen.getByText('Tesla T4')).toBeInTheDocument()
  expect(screen.getByText('已分配 / 总数')).toBeInTheDocument()
  expect(screen.getByText('1 小时')).toBeInTheDocument()
  rerender(<PoolCard pool={pool({ id: 'gpu-standard', gpu_model: 'Tesla T4',
    gpu_count_total: 2, gpu_count_allocated: 1, max_lease_seconds: 0 })} tier="basic" onRequest={() => {}} />)
  expect(screen.queryByText('0 秒')).not.toBeInTheDocument()
  expect(screen.queryByText('最长租期')).not.toBeInTheDocument()
  rerender(<PoolCard pool={pool({ id: 'gpu-standard', gpu_model: 'Tesla T4',
    gpu_count_total: 2, gpu_count_allocated: 1, max_lease_seconds: undefined })} tier="basic" onRequest={() => {}} />)
  expect(screen.queryByText('0 秒')).not.toBeInTheDocument()
  expect(screen.queryByText('最长租期')).not.toBeInTheDocument()
})

it('CPU pool links to the verified Coder template entry as 创建工作区', () => {
  render(<PoolCard pool={pool({})} tier="basic" onRequest={() => {}} cpuCreateHref="/templates" />)
  const link = screen.getByRole('link', { name: '创建工作区' })
  expect(link).toHaveAttribute('href', '/templates')
  expect(screen.getByText(/额度内直接创建，无需审批/)).toBeInTheDocument()
})

