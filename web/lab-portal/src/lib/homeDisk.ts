import type { Home, HomeDiskUsage, HomeQuota } from '../api/types'

// Provisioning changes a target. Only the confirmed disk can be used.
export function hasReadyHome(home?: Home) {
  return home?.status === 'READY' && home.quota?.configured === true
}

export function homeTargetReached(home: Home, target: number | null | undefined) {
  return hasReadyHome(home) && target != null && target === home.quota.hard_limit_bytes
}

function size(n: number | null | undefined): n is number {
  return n != null && Number.isSafeInteger(n) && n >= 0
}

function measurement(disk?: HomeDiskUsage) {
  if (!disk || (disk.status !== 'fresh' && disk.status !== 'stale')) return null
  const { used_bytes: used, total_bytes: total, available_bytes: free, observed_at: at } = disk
  if (!size(used) || (total != null && (!size(total) || total === 0 || used > total))) return null
  const observed = at && Number.isFinite(Date.parse(at)) ? at : undefined
  if (disk.status === 'stale' && !observed) return null
  // Only use a reported free count from the same filesystem sample.
  // Quotas, old measurements and newer capacities cannot be combined.
  const available = size(free) && size(total) && used + free <= total ? free : null
  const { files, free_files: freeFiles } = disk
  const counted = size(files) && files > 0 && size(freeFiles) && freeFiles <= files
  if (disk.source === 'kubelet' && (!observed || !counted || available == null)) return null
  const lowFiles = counted && freeFiles / files < 0.05
  return { status: disk.status, used, total, available, observed, source: disk.source, lowFiles }
}

export function homeUsage(disk?: HomeDiskUsage, quota?: HomeQuota) {
  const workspace = measurement(disk)
  if (workspace?.status === 'fresh') return workspace
  const storage = measurement(
    quota?.usage_status
      ? {
          status: quota.usage_status,
          used_bytes: quota.used_bytes,
          observed_at: quota.usage_observed_at,
          source: quota.usage_source ?? undefined,
        }
      : undefined,
  )
  if (storage?.status === 'fresh' || !workspace) return storage
  if (!storage) return workspace
  return storage.observed && workspace.observed && Date.parse(storage.observed) > Date.parse(workspace.observed)
    ? storage
    : workspace
}
