import type { EnvironmentVersion, WorkspaceImage } from '../api/environments'
import { r15Client } from '../api/r15-adapter'
import { usePortal } from '../portal/PortalProvider'
import { dedupeWorkspaceImages } from '../lib/workspace_catalog'
import { useAsync } from './useAsync'

export function currentBuild(version: EnvironmentVersion, image: WorkspaceImage) {
  return version.status === 'published' && image.kind !== 'personal' &&
    version.coder_template_version_id === image.template_version_id &&
    version.creation_options?.some(option => option.pool === image.pool &&
      option.coder_environment_value === image.environment && option.template_slug === image.template_slug)
}

export function tools(version?: EnvironmentVersion) {
  if (!version) return ''
  return [
    version.python_version && 'Python ' + version.python_version,
    version.pytorch_version && 'PyTorch ' + version.pytorch_version,
    version.cuda_version && 'CUDA ' + version.cuda_version,
    version.ide_version && 'IDE ' + version.ide_version,
  ].filter(Boolean).join(' · ')
}

export function useOfficialImages() {
  const { api, me } = usePortal()
  const owner=me?.subject.coder_user_id
  return useAsync(async () => {
    const result = await r15Client(api).listWorkspaceImages()
    if (!result) return null
    return dedupeWorkspaceImages(result.items).filter(image => image.kind !== 'personal')
  }, [api, owner], owner)
}
