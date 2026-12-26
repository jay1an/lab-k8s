// One student, a CPU workspace allowance and training-only GPU access.
// All operations are intercepted by portalPage, with no live credentials.
const { fixture } = require('./portal.cjs')
const { gpu, t4 } = require('./training-profile.cjs')

function setup() {
  const me = fixture('me/me-basic')
  Object.assign(me.subject, { username: 'linxy', display_name: '林晓雨', academic_role: 'student' })
  me.training_allowance = { standard_cards: 1, max_minutes: 480 }
  const now = new Date().toISOString()
  me.home.disk_usage = { used_bytes: 2 ** 31, observed_at: now, status: 'fresh' }
  const id = crypto.randomUUID()
  const spec = {
    project: 'projects/图像识别',
    script: 'train.py',
    args: [],
    gpu_count: 1,
    launcher: 'python',
    minutes: 60,
    cpu: 1,
    memory_gib: 2,
    environment: t4.environment,
    gpu_tier: 'standard',
  }
  const job = {
    id,
    spec,
    status: 'succeeded',
    output: 'LabRuns/' + id,
    created_at: now,
    updated_at: now,
    started_at: now,
    finished_at: now,
    exit_code: 0,
  }
  const drive = {
    projects: true,
    cloud_exchange: true,
    exchange_bytes: 10 * 2 ** 30,
    datasets: true,
    models: true,
  }
  const values = {
    '/api/v2/workspaces': { workspaces: [], count: 0 },
    '/workspaces': { items: [], next_cursor: null },
    '/requests': { items: [], next_cursor: null },
    '/workspace-images': { items: [] },
    '/me': me,
    '/me/storage-access': drive,
    '/training/jobs': { items: [job], next_cursor: null },
    '/training/capabilities': {
      enabled: true,
      gpu_type: gpu,
      gpu_count: 1,
      max_active: 1,
      max_minutes: 1440,
      examples: ['linear'],
      profiles: [t4],
      launchers: ['python', 'torchrun'],
    },
    '/gpu-types': { items: [], tiers: { standard: { capacity_known: true, total: 4, available: 3 } } },
    '/me/gpu-authorizations': { items: [], pools: { 'gpu-standard': { base_cards: 0, remaining_cards: 0 } } },
  }
  const control = { mode: 'normal' }
  const release = Promise.withResolvers()
  async function respond(method, key) {
    if (method !== 'GET' || !Object.hasOwn(values, key)) return
    if (key === '/me/storage-access') {
      if (control.mode === 'offline') return { status: 503, json: { code: 'UNAVAILABLE' } }
      if (control.mode === 'delay') {
        await release.promise
      }
    }
    return { json: values[key] }
  }
  return { me, job, drive, values, control, release, respond }
}

module.exports = { setup }
