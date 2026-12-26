import type { StorageAccess } from '../api/types'

// R76 responses predate per-folder flags. A missing current response must
// never make a remembered folder available to the next signed-in student.
export function hasProjectViews(access?: StorageAccess, legacyTrainingAccess = true) {
  if (!access) return false
  if (access.projects !== undefined) return access.projects
  return legacyTrainingAccess && access.cloud_exchange === undefined && access.exchange_bytes > 0
}

export function hasCloudExchange(access?: StorageAccess) {
  return !!access && access.exchange_bytes > 0 && access.cloud_exchange !== false
}
