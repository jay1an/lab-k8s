export type ProfileKey = 'starter' | 'research'
export type StudentProfile = {
  key: ProfileKey
  cores: number
  memory_gib: number
  home_gib: number
  workspaces: number
}
export type StudentSetup =
  | { stage: 'available'; options: StudentProfile[] }
  | { stage: 'namespace' | 'storage' | 'ready' | 'failed'; profile: ProfileKey }
  | { stage: 'blocked'; reason: 'disabled' | 'existing_setup' | 'suspended' | 'ineligible' }

const isKey = (key: unknown): key is ProfileKey => key === 'starter' || key === 'research'
const positive = (v: unknown) => typeof v === 'number' && Number.isSafeInteger(v) && v > 0

// Never offer a plan if its actual CPU, disk or memory ceiling is missing.
export function studentSetup(raw: unknown): StudentSetup {
  const item = raw as StudentSetup | null
  if (item && item.stage === 'available') {
    const rows = item.options
    if (Array.isArray(rows) && rows.length && rows.every(row => row && isKey(row.key)
        && [row.cores, row.memory_gib, row.home_gib, row.workspaces].every(positive))
        && new Set(rows.map(row => row.key)).size === rows.length) return item
  } else if (item && item.stage === 'blocked') {
    if (['disabled', 'existing_setup', 'suspended', 'ineligible'].includes(item.reason)) return item
  } else if (item && ['namespace', 'storage', 'ready', 'failed'].includes(item.stage) && isKey(item.profile)) {
    return item
  }
  throw new Error('暂时无法确认可选配置，请刷新。')
}
