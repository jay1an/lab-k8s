import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { RequestActivity } from '../components/RequestActivity'
import type { AccessRequest } from '../api/types'

const tierRequest = {
  id: 'r1',
  subject_id: 's1',
  pool: 'gpu-standard',
  status: 'PENDING',
  spec: { cpu_millicores: 0, memory_bytes: 0, gpu_standard: 2, gpu_premium: 0 },
  duration_seconds: 3600,
  reason: 'tier',
  created_at: '2026-12-07T00:00:00Z',
  updated_at: '2026-12-07T00:00:00Z',
  gpu_scope: 'tier',
} satisfies AccessRequest
describe('R40 tier grant display', () => {
  it('shows tier and count without zero CPU/RAM or type sentinel', () => {
    render(
      <MemoryRouter>
        <RequestActivity item={tierRequest} />
      </MemoryRouter>,
    )
    expect(screen.getByText('标准 GPU · 2 张')).toBeInTheDocument()
    expect(screen.queryByText(/0 vCPU/)).not.toBeInTheDocument()
    expect(screen.queryByText(/型号未记录/)).not.toBeInTheDocument()
  })
})
