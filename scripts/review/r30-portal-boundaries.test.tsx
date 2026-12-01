import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { HomeCard } from '../components/HomeCard'
import type { Home } from '../api/types'

const home = {
  coder_user_id: '913005cc-de2e-4ecc-a987-8dd770bcaf98', status: 'READY',
  quota: { configured: true, enforce: 'project_quota', hard_limit_bytes: 107374182400,
    used_bytes: 4096, usage_status: 'stale', usage_observed_at: '2026-11-29T10:00:00Z', usage_source: 'project_quota' },
  disk_usage: { status: 'unavailable', total_bytes: null, used_bytes: null, available_bytes: null, observed_at: null, source: 'coder_agent' },
  storage_location: { status: 'fresh', kind: 'nfs', nodes: [{ name: 'storage-node', disk_path: '/data' }], observed_at: '2026-11-29T10:00:00Z' },
} as unknown as Home

describe('R30 W2 response at the actual field paths', () => {
  it('shows the project-quota source instead of an unavailable Agent source', () => {
    render(<HomeCard home={home} limitBytes={107374182400} />)
    expect(screen.getByText(/来源：内核项目配额/)).toBeInTheDocument()
  })
  it('keeps the quota observation time and stale label', () => {
    render(<HomeCard home={home} limitBytes={107374182400} />)
    expect(screen.getByText(/上次用量采样.*非实时，已过期/)).toBeInTheDocument()
  })
})
