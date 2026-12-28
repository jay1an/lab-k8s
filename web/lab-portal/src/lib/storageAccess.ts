import { hasReadyHome } from './homeDisk'
import type { Me, StorageAccess } from '../api/types'
import { cloudFilesUrl, paperUrl, personalFolderUrl } from './cloudDrive'
import type { CloudDriveConfig } from './cloudDrive'
import { awaitingFirstHome } from './pool_access'

// R76 responses predate per-folder flags. A missing current response must
// never make a remembered folder available to the next signed-in student.
function hasProjectViews(access?: StorageAccess, legacyTrainingAccess = true) {
  if (!access) return false
  if (access.projects !== undefined) return access.projects
  return legacyTrainingAccess && access.cloud_exchange === undefined && access.exchange_bytes > 0
}

function hasCloudExchange(access?: StorageAccess) {
  return !!access && access.exchange_bytes > 0 && access.cloud_exchange !== false
}

// Home, the exchange disk and Cloud groups are separate grants. In particular,
// a read-only workspace mount does not grant access to the Cloud publisher.
export function cloudLinks(
  cloud: CloudDriveConfig,
  me: Me | null,
  access?: StorageAccess,
  legacyTrainingAccess = true,
) {
  const role = me?.subject.academic_role
  const enabled = cloud.enabled && me?.subject.status === 'active'
  const teacher = role === 'teacher' || role === 'both'
  const student = role === 'student' || role === 'both'
  const library = enabled && !awaitingFirstHome(me) && (role !== 'teacher' || me.subject.is_admin)
  const home = enabled && hasReadyHome(me.home) &&
    hasProjectViews(access, legacyTrainingAccess)
  const results = (job?: string) => home ? personalFolderUrl(cloud, 'results', job) : ''
  return {
    enabled,
    root: enabled ? cloud.url : '',
    files: enabled ? cloudFilesUrl(cloud) : '',
    projects: home ? personalFolderUrl(cloud, 'projects') : '',
    results: results(),
    jobResults: results,
    exchange: enabled && hasCloudExchange(access) ? cloudFilesUrl(cloud, true) : '',
    library,
    datasets: library ? cloud.datasetsUrl : '',
    models: library ? cloud.modelsUrl : '',
    papers: enabled && role ? paperUrl(cloud) : '',
    review: enabled && teacher ? paperUrl(cloud, 'review') : '',
    students: enabled && teacher ? paperUrl(cloud, 'students') : '',
    mine: enabled && student ? paperUrl(cloud, 'mine') : '',
  }
}
