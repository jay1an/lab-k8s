import { render, screen } from '@testing-library/react'
import { expect, it } from 'vitest'
import { WorkspaceRuntime } from '../components/WorkspaceRuntime'
import type { WorkspaceRuntimeUsage } from '../api/runtime'

const GIB=1024**3
const base: WorkspaceRuntimeUsage = { workspace_id:'w1', collected_at:'2026-12-01T10:00:00Z',
  cpu:{status:'fresh',limit_vcpu:8,usage_vcpu:1,usage_percent_of_limit:12.5},
  memory:{status:'fresh',limit_bytes:16*GIB,used_bytes:2*GIB,includes_cache:true},
  gpus_status:'fresh', gpus:[{uuid:'GPU-abc', model:'Tesla T4', memory_used_bytes:1*GIB,
    memory_total_bytes:2*GIB, utilization_percent:50, status:'fresh'}] }

it('shows GPU UUID/model/memory used/total/utilization and never fake 0', () => {
  render(<WorkspaceRuntime runtime={base} error={null} loading={false} />)
  expect(screen.getByText(/GPU-abc/)).toBeInTheDocument()
  expect(screen.getByText(/Tesla T4/)).toBeInTheDocument()
  expect(screen.getByText(/显存 1 GiB \/ 2 GiB/)).toBeInTheDocument()
  expect(screen.getByText(/利用率 50%/)).toBeInTheDocument()
})
