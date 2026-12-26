import { cloudDriveConfig } from '../lib/cloudDrive'
import { cloudLinks } from '../lib/storageAccess'
import { usePortal } from './PortalProvider'
import { useStorageAccess } from './StorageAccess'

export function useCloudLinks(legacyTrainingAccess = true) {
  const { me } = usePortal()
  const { access } = useStorageAccess()
  return cloudLinks(cloudDriveConfig(), me, access, legacyTrainingAccess)
}
