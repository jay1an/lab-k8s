import { seedUsers, seedAudit } from './roster'
import type { AccessRequest, AdminUser, Grant, Me } from '../types'
import type { Persona } from '../index'
import { TIER_USES, UUID, at, defaultSpec, clone, type PreviewState } from './shared'
import meAdmin from '../../fixtures/me/me-admin.json'
import meAdvanced from '../../fixtures/me/me-advanced.json'
import meBasic from '../../fixtures/me/me-basic.json'
import meGpu from '../../fixtures/me/me-gpu.json'
import meOnboarding from '../../fixtures/me/me-onboarding.json'

const CSRF = 'fixture-only-csrf-not-a-real-credential'
function personaMe(persona: Persona): Me {
  const source = {
    basic: meBasic,
    gpu: meGpu,
    advanced: meAdvanced,
    admin: meAdmin,
    onboarding: meOnboarding,
  }[persona]
  return clone(source as Me)
}

function extraCards(
  subjectId: string,
  grantId: string,
  requestId: string,
  count: number,
  from: number,
  until: number,
): Grant {
  return {
    id: UUID(grantId),
    subject_id: subjectId,
    request_id: UUID(requestId),
    spec: {
      pool: 'gpu-standard',
      gpu_tier: 'standard',
      gpu_scope: 'tier_extra',
      max_spec: defaultSpec({ gpu_standard: count }),
      max_uses: TIER_USES,
      max_concurrent: count,
    },
    state: until <= 0 ? 'EXPIRED' : from > 0 ? 'SCHEDULED' : 'ACTIVE',
    valid_from: at(from),
    valid_until: at(until),
    uses_consumed: 0,
    workspace_id: null,
    revoked_at: null,
    revoke_reason: '',
    created_by: UUID('a1'),
    created_at: at(Math.min(from, -2)),
  }
}

export function buildState(persona: Persona): PreviewState {
  const me = personaMe(persona)
  me.csrf_token = CSRF
  const subject = me.subject
  const subjectId = subject.coder_user_id

  // Synthetic usage so the overview exercises used/reserved/remaining rather
  // than showing an all-zero empty account.
  if (persona === 'gpu' || persona === 'advanced' || persona === 'admin') {
    me.usage.usage = {
      cpu_millicores: 4000,
      memory_bytes: 16 * 1024 ** 3,
      gpu_standard: persona === 'gpu' ? 1 : 0,
      gpu_premium: 0,
      workspaces: 1,
      scratch_bytes: 0,
      home_bytes: null,
    }
    me.usage.reserved = {
      cpu_millicores: 1000,
      memory_bytes: 4 * 1024 ** 3,
      gpu_standard: 0,
      gpu_premium: 0,
      workspaces: 0,
      scratch_bytes: 0,
      home_bytes: null,
    }
    me.usage.usage_source = 'ledger'
    me.usage.effective = {
      cpu_millicores: Math.max(0, (me.usage.limits.cpu_millicores ?? 0) - 5000),
      memory_bytes: Math.max(0, (me.usage.limits.memory_bytes ?? 0) - 20 * 1024 ** 3),
      gpu_standard: Math.max(0, (me.usage.limits.gpu_standard ?? 0) - (me.usage.usage.gpu_standard ?? 0)),
      gpu_premium: me.usage.limits.gpu_premium,
      workspaces: Math.max(0, (me.usage.limits.max_workspaces ?? 0) - 1),
      scratch_bytes: me.usage.limits.scratch_bytes,
      home_bytes: null,
    }
  }

  const grants: Grant[] = []

  if (persona === 'basic')
    grants.push(extraCards(subjectId, 'g1', 'r11', 1, -1, 6), extraCards(subjectId, 'g2', 'r2', 1, -30, -6))
  if (persona === 'gpu') grants.push(extraCards(subjectId, 'g3', 'r12', 2, -4, 2))
  if (persona === 'advanced') grants.push(extraCards(subjectId, 'g4', 'r4', 2, 1, 6))
  me.grants = []

  const users = seedUsers(me)
  const requests =
    persona === 'admin' ? approvalQueue(subjectId, users) : memberRequests(persona, subjectId, grants)
  const audit = seedAudit(subjectId, grants)
  return { me, requests, grants, users, audit }
}

function memberRequests(persona: Persona, subjectId: string, grants: Grant[]): AccessRequest[] {
  const requests: AccessRequest[] = []
  if (persona === 'basic') {
    requests.push({
      id: UUID('r10'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ gpu_standard: 1 }),
      duration_seconds: 8 * 3600,
      reason: 'Fine-tune a small vision model for the lab demo.',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: null,
      created_at: at(-3),
      updated_at: at(-3),
    })
    requests.push({
      id: UUID('r11'),
      subject_id: subjectId,
      status: 'APPROVED',
      spec: defaultSpec({ gpu_standard: 1 }),
      duration_seconds: 24 * 3600,
      reason: 'Temporary T4 allocation for preprocessing.',
      gpu_tier: 'standard',
      gpu_scope: 'tier_extra',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: grants[0]?.id ?? null,
      created_at: at(-2),
      updated_at: at(-1),
      decision: { actor_id: UUID('a1'), reason: 'Approved for seven hours.', decided_at: at(-1) },
    })
  }
  if (persona === 'gpu') {
    requests.push({
      id: UUID('r12'),
      subject_id: subjectId,
      status: 'APPROVED',
      spec: defaultSpec({ gpu_standard: 2, cpu_millicores: 4000 }),
      duration_seconds: 6 * 3600,
      reason: 'Two-GPU evaluation run on the T4 pool.',
      pool: 'gpu-standard',
      gpu_scope: 'tier_extra',
      gpu_tier: 'standard',
      workspace_id: null,
      grant_id: grants[0]?.id ?? null,
      created_at: at(-5),
      updated_at: at(-4),
      decision: { actor_id: UUID('a1'), reason: 'Approved.', decided_at: at(-4) },
    })
  }
  if (persona === 'advanced') {
    requests.push({
      id: UUID('r13'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ gpu_standard: 2 }),
      duration_seconds: 12 * 3600,
      reason: 'Extended GPU session for a multi-seed experiment.',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: null,
      created_at: at(-1),
      updated_at: at(-1),
    })
  }
  if (persona === 'onboarding') {
    requests.push({
      id: UUID('r14'),
      subject_id: subjectId,
      status: 'PENDING',
      spec: defaultSpec({ cpu_millicores: 4000, memory_bytes: 16 * 1024 ** 3 }),
      duration_seconds: 48 * 3600,
      reason: 'First CPU workspace for a new member.',
      pool: 'cpu',
      workspace_id: null,
      grant_id: null,
      created_at: at(-2),
      updated_at: at(-2),
    })
  }

  return requests
}

function approvalQueue(subjectId: string, users: AdminUser[]): AccessRequest[] {
  const requests: AccessRequest[] = []
  // A request owned by the admin, so the queue can demonstrate that
  // self-approval is blocked.
  requests.push({
    id: UUID('r15'),
    subject_id: subjectId,
    status: 'PENDING',
    spec: defaultSpec({ cpu_millicores: 4000 }),
    duration_seconds: 4 * 3600,
    reason: 'Admin test request used to check self-approval handling.',
    pool: 'cpu',
    workspace_id: null,
    grant_id: null,
    created_at: at(-4),
    updated_at: at(-4),
  })
  requests.push(
    {
      id: UUID('r20'),
      subject_id: UUID('20'),
      subject: users[1]!.subject,
      status: 'PENDING',
      gpu_tier: 'standard',
      gpu_scope: 'tier_extra',
      spec: defaultSpec({ gpu_standard: 2, cpu_millicores: 4000 }),
      duration_seconds: 12 * 3600,
      reason: 'Run the shared T4 benchmark suite with two GPUs.',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: null,
      created_at: at(-6),
      updated_at: at(-6),
    },
    {
      id: UUID('r23'),
      subject_id: UUID('20'),
      subject: users[1]!.subject,
      status: 'PENDING',
      gpu_scope: 'training',
      gpu_tier: 'standard',
      spec: defaultSpec({ gpu_standard: 2, cpu_millicores: 0, memory_bytes: 0 }),
      duration_seconds: 7200,
      reason: '验证两张 T4 上的分布式训练。',
      pool: 'gpu-standard',
      workspace_id: null,
      grant_id: null,
      created_at: at(-3),
      updated_at: at(-3),
    },
    {
      id: UUID('r21'),
      subject_id: UUID('21'),
      subject: users[2]!.subject,
      status: 'PENDING',
      spec: defaultSpec({ gpu_premium: 1, cpu_millicores: 8000 }),
      duration_seconds: 4 * 3600,
      reason: 'Premium GPU trial requested for a latency study.',
      pool: 'gpu-premium',
      workspace_id: null,
      grant_id: null,
      created_at: at(-2),
      updated_at: at(-2),
    },
  )

  return requests
}
