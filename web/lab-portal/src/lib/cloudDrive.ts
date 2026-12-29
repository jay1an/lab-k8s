import { trainingID } from '../api/training'

export interface CloudDriveConfig {
  enabled: boolean;
  libraryEnabled: boolean;
  url: string;
  datasetsUrl: string;
  modelsUrl: string;
}

const CLOUD_ROOT = "https://cloud.lab.apple1ab.site/";
const files = '/apps/files/files'
const destinations = {
  files,
  exchange: files + '?dir=' + encodeURIComponent('/我的实验文件'),
  datasets: '/apps/lab_library/datasets',
  models: '/apps/lab_library/models',
  papers: '/apps/lab_papers/',
  review: '/apps/lab_papers/?view=review',
  students: '/apps/lab_papers/?view=students',
  mine: '/apps/lab_papers/?view=mine',
}

// The lab gateway's generic /login redirect omits the destination. The lab
// provider accepts the same internal path with or without a Cloud session.
// These are fixed routes. Never forward a URL supplied by a visitor.
function destination(origin: string, key: keyof typeof destinations): string {
  try {
    const url = new URL(destinations[key], origin);
    if (origin === CLOUD_ROOT) {
      const entry = new URL('/apps/user_oidc/login/1', origin)
      entry.searchParams.set('redirectUrl', url.pathname + url.search)
      return entry.href
    }
    return url.origin === new URL(origin).origin ? url.toString() : "";
  } catch {
    return "";
  }
}

/**
 * 实验室网盘入口。
 * - 我的文件沿用现有网盘关闭开关 VITE_CLOUD_DRIVE_ENABLED=disabled；
 * - 公共数据集/模型默认直达，显式 VITE_CLOUD_LIBRARY_ENABLED=disabled 关闭；
 * - 所有地址由可信 HTTPS 网盘根生成，不带 token/用户标识。
 */
export function cloudDriveConfig(): CloudDriveConfig {
  const raw = (import.meta.env.VITE_CLOUD_DRIVE_URL as string | undefined) || CLOUD_ROOT;
  let origin = "";
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:") throw new Error("https required");
    origin = `${parsed.origin}/`;
  } catch {
    return { enabled: false, libraryEnabled: false, url: "", datasetsUrl: "", modelsUrl: "" };
  }
  const enabled = import.meta.env.VITE_CLOUD_DRIVE_ENABLED !== "disabled";
  if (!enabled) return { enabled: false, libraryEnabled: false, url: "", datasetsUrl: "", modelsUrl: "" };
  const libraryEnabled = import.meta.env.VITE_CLOUD_LIBRARY_ENABLED !== "disabled";
  return {
    enabled: true,
    libraryEnabled,
    url: origin,
    datasetsUrl: libraryEnabled ? destination(origin, "datasets") : "",
    modelsUrl: libraryEnabled ? destination(origin, "models") : "",
  };
}

export function paperUrl(cloud: CloudDriveConfig, view: 'papers' | 'review' | 'students' | 'mine' = 'papers'): string {
  return cloud.enabled ? destination(cloud.url, view) : ''
}

export function cloudFilesUrl(cloud: CloudDriveConfig, exchange = false): string {
  if (!cloud.enabled) return ''
  return destination(cloud.url, exchange ? 'exchange' : 'files')
}

export type CloudFolderSource = 'projects' | 'exchange' | 'datasets' | 'models'

// These are the only Home views published by the lab Cloud provider.
// Never accept a directory or redirect target from a job or a route.
export function personalFolderUrl(cloud: CloudDriveConfig, view: 'projects' | 'results', job?: string): string {
  if (!cloud.enabled || cloud.url !== CLOUD_ROOT) return ''
  if (view !== 'projects' && view !== 'results') return ''
  if (job !== undefined && (view !== 'results' || !trainingID.test(job))) return ''
  const folder = view === 'projects' ? '/我的项目' : '/训练结果' + (job ? '/' + job : '')
  const entry = new URL('/apps/user_oidc/login/1', CLOUD_ROOT)
  entry.searchParams.set('redirectUrl', files + '?dir=' + encodeURIComponent(folder))
  return entry.href
}

export function cloudFolderPickerEnabled(): boolean {
  const config = cloudDriveConfig()
  return config.enabled && config.url === CLOUD_ROOT && typeof BroadcastChannel !== 'undefined'
}

export function cloudFolderPickerUrl(purpose: 'project' | 'input', ticket: string, source: CloudFolderSource,
  available: Record<CloudFolderSource, boolean>): string {
  const drives: CloudFolderSource[] = ['projects', 'exchange']
  if (purpose === 'input') drives.push('datasets', 'models')
  const sources = drives.filter(d => available[d])
  if (!cloudFolderPickerEnabled() || !['project', 'input'].includes(purpose) ||
      !trainingID.test(ticket) || !sources.includes(source)) throw Error('网盘选择器不可用。')
  const entry = new URL('/apps/user_oidc/login/1', CLOUD_ROOT)
  entry.searchParams.set('redirectUrl', '/apps/portal_link/pick/' + purpose + '/' + ticket +
    '?drive=' + source + '&picker=2&sources=' + sources.join(','))
  return entry.href
}
