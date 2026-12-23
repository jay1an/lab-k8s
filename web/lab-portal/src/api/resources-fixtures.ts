// Demo data for the R5 read-only extension. Everything here is synthetic and
// only used when the URL explicitly requests fixture mode.
import type {
  Connection,
  ResourceNode,
  ResourceSnapshot,
  SourceStatus,
  WorkspaceConnections,
  WorkspaceList,
  WorkspaceSummary,
} from './resources-types'
import rawSnapshot from '../fixtures/resources/resources-mixed-synthetic.json'
import rawWorkspaces from '../fixtures/resources/workspaces-own-synthetic.json'
import rawConnections from '../fixtures/resources/connections-synthetic.json'

export type ResourceScenario =
  | 'fresh'
  | 'degraded'
  | 'unknown'
  | 'unsafe'
  | 'expired'
  | 'expired-failing'
  | 'failing'
  | 'session'
  | 'stopped'

export const RESOURCE_SCENARIOS: ResourceScenario[] = [
  'fresh',
  'degraded',
  'unknown',
  'unsafe',
  'expired',
  'expired-failing',
  'failing',
  'session',
  'stopped',
]

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T

function iso(offsetMillis: number, now: number): string {
  return new Date(now + offsetMillis).toISOString()
}

function freshStatus(now: number): SourceStatus {
  return { status: 'fresh', observed_at: iso(-20_000, now), fresh_until: iso(70_000, now), reason_code: null }
}

function withTimes(node: ResourceNode, now: number): ResourceNode {
  const status = freshStatus(now)
  return {
    ...node,
    sources: {
      inventory: { ...status },
      allocations: { ...status },
      metrics: { ...status },
      gpu_telemetry: { ...status },
    },
  }
}

export function resourceSnapshot(scenario: ResourceScenario, now: number = Date.now()): ResourceSnapshot {
  const snapshot = clone(rawSnapshot) as ResourceSnapshot
  snapshot.generated_at = iso(0, now)
  snapshot.nodes = snapshot.nodes.map((node) => withTimes(node, now))
  const status = freshStatus(now)
  snapshot.sources = {
    inventory: { ...status },
    allocations: { ...status },
    metrics: { ...status },
    gpu_telemetry: { ...status },
  }

  if (scenario === 'expired' || scenario === 'expired-failing') {
    // 来源仍自称 fresh，但 fresh_until 已过：页面必须按本地时间判过期。
    for (const source of [snapshot.sources, ...snapshot.nodes.map((node) => node.sources)]) {
      for (const value of Object.values(source)) {
        value.status = 'fresh'
        value.observed_at = iso(-300_000, now)
        value.fresh_until = iso(-60_000, now)
        value.reason_code = null
      }
    }
    return snapshot
  }

  if (scenario === 'fresh' || scenario === 'unsafe' || scenario === 'failing' || scenario === 'session') return snapshot

  if (scenario === 'degraded') {
    // Metrics for one compute node are unavailable; the summary must not sum
    // only the healthy nodes and call it complete.
    const node = snapshot.nodes.find((item) => item.name === 'compute-demo-02')
    if (node) {
      node.usage = null
      node.sources.metrics = {
        status: 'unavailable',
        observed_at: null,
        fresh_until: null,
        reason_code: 'source_error',
      }
      node.sources.gpu_telemetry = {
        status: 'stale',
        observed_at: iso(-180_000, now),
        fresh_until: iso(-90_000, now),
        reason_code: 'expired',
      }
      node.gpu_devices_complete = false
      node.gpu_devices = node.gpu_devices.map((device) => ({
        ...device,
        memory_used_bytes: null,
        utilization_percent: null,
        allocation: 'unknown',
      }))
    }
    snapshot.sources.metrics = {
      status: 'unavailable',
      observed_at: null,
      fresh_until: null,
      reason_code: 'source_error',
    }
    snapshot.sources.gpu_telemetry = {
      status: 'stale',
      observed_at: iso(-180_000, now),
      fresh_until: iso(-90_000, now),
      reason_code: 'expired',
    }
    snapshot.summary.usage = null
    return snapshot
  }

  // scenario === 'unknown': allocations could not be collected at all.
  snapshot.sources.allocations = {
    status: 'unknown',
    observed_at: null,
    fresh_until: null,
    reason_code: 'not_collected',
  }
  for (const node of snapshot.nodes) {
    node.allocated = null
    node.remaining = null
    node.sources.allocations = {
      status: 'unknown',
      observed_at: null,
      fresh_until: null,
      reason_code: 'not_collected',
    }
  }
  snapshot.summary.allocated = null
  snapshot.summary.remaining = null
  return snapshot
}

const workspaceBase = clone(rawWorkspaces) as WorkspaceList
const connectionBase = clone(rawConnections) as WorkspaceConnections

function workspace(now: number, overrides: Partial<WorkspaceSummary> & Pick<WorkspaceSummary, 'id' | 'name' | 'status'>): WorkspaceSummary {
  return {
    owner_id: '11111111-1111-4111-8111-111111111111',
    owner_name: 'demo-member',
    agent_status: 'connected',
    coder_url: `https://coder.example.invalid/@demo-member/${overrides.name}`,
    observed_at: iso(-25_000, now),
    ...overrides,
  }
}

export function workspaceList(now: number = Date.now(), stopped = false): WorkspaceList {
  const running = workspaceBase.items[0]!
  return {
    items: [
      {
        ...running,
        status: stopped ? 'stopped' : running.status,
        agent_status: stopped ? 'disconnected' : running.agent_status,
        observed_at: iso(-25_000, now),
        extra_valid_until: iso(3_600_000, now),
        extra_state: stopped ? 'released' : 'active',
      },
      workspace(now, {
        id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
        name: 'demo-paused',
        status: 'stopped',
        agent_status: 'disconnected',
      }),
      workspace(now, {
        id: 'cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        name: 'demo-starting',
        status: 'starting',
        agent_status: 'connecting',
      }),
    ],
    next_cursor: null,
  }
}

function connection(
  kind: Connection['kind'],
  status: Connection['status'],
  access_mode: Connection['access_mode'],
  href: string | null = null,
  command: string | null = null,
  reason_code: Connection['reason_code'] = null,
): Connection {
  return { kind, status, access_mode, href, command, reason_code }
}

export function workspaceConnections(
  workspaceId: string,
  scenario: ResourceScenario,
  now: number = Date.now(),
): WorkspaceConnections {
  const base = { ...clone(connectionBase), workspace_id: workspaceId, observed_at: iso(-15_000, now) }
  if (workspaceId === 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb') {
    return {
      ...base,
      workspace_status: 'stopped',
      coder_url: 'https://coder.example.invalid/@demo-member/demo-paused',
      items: [
        connection('terminal', 'stopped', 'none', null, null, 'workspace_stopped'),
        connection('jupyterlab', 'stopped', 'none', null, null, 'workspace_stopped'),
        connection('vscode_web', 'stopped', 'none', null, null, 'workspace_stopped'),
        connection('vscode_desktop', 'stopped', 'none', null, null, 'workspace_stopped'),
        connection('ssh', 'stopped', 'none', null, null, 'workspace_stopped'),
        connection('ports', 'stopped', 'none', null, null, 'workspace_stopped'),
      ],
    }
  }
  if (workspaceId === 'cccccccc-cccc-4ccc-8ccc-cccccccccccc') {
    return {
      ...base,
      workspace_status: 'starting',
      coder_url: 'https://coder.example.invalid/@demo-member/demo-starting',
      items: [
        connection('terminal', 'starting', 'none', null, null, 'workspace_starting'),
        connection('jupyterlab', 'starting', 'none', null, null, 'app_starting'),
        connection('vscode_web', 'not_configured', 'none', null, null, 'app_not_configured'),
        connection('vscode_desktop', 'handoff', 'coder_handoff', 'https://coder.example.invalid/@demo-member/demo-starting', null, 'agent_connecting'),
        connection('ssh', 'starting', 'none', null, null, 'workspace_starting'),
        connection('ports', 'handoff', 'coder_handoff', 'https://coder.example.invalid/@demo-member/demo-starting', null, 'official_handoff_required'),
      ],
    }
  }

  if (scenario === 'unsafe') {
    return {
      ...base,
      items: base.items.map((item) => {
        if (item.kind === 'terminal') {
          return { ...item, href: 'javascript:alert(document.cookie)' }
        }
        if (item.kind === 'jupyterlab') {
          return { ...item, href: 'https://evil.example.invalid/collect' }
        }
        return item
      }),
    }
  }

  return base
}

export function workspaceIdsForDemo(): string[] {
  return workspaceList().items.map((item) => item.id)
}

export function isKnownWorkspace(id: string): boolean {
  return workspaceIdsForDemo().includes(id)
}
