import type { Grant } from '../api/types'
import sample from '../fixtures/me/me-basic.json'

export function workspaceGrant(overrides: Partial<Grant> = {}, cards = 1): Grant {
  const now = Date.now()
  return {
    id: '40a7cc08-fb97-4148-baa1-5da1b7cdf7f1',
    request_id: '0a333ae2-2625-40d9-a3f1-39634dcc91bb',
    subject_id: sample.subject.coder_user_id,
    state: 'ACTIVE',
    created_at: new Date(now - 3600_000).toISOString(),
    valid_from: new Date(now - 3600_000).toISOString(),
    valid_until: new Date(now + 3600_000).toISOString(),
    uses_consumed: 0,
    spec: {
      pool: 'gpu-standard',
      gpu_scope: 'tier_extra',
      max_uses: 1,
      max_concurrent: 1,
      max_spec: { cpu_millicores: 8000, memory_bytes: 8 * 1024 ** 3, gpu_standard: cards, gpu_premium: 0 },
    },
    ...overrides,
  }
}
