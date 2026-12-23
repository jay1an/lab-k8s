export interface CloudDriveConfig {
  enabled: boolean;
  libraryEnabled: boolean;
  url: string;
  datasetsUrl: string;
  modelsUrl: string;
}

const CLOUD_ROOT = "https://cloud.lab.apple1ab.site/";

function sameOriginUrl(origin: string, path: string): string {
  try {
    const url = new URL(path, origin);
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
    datasetsUrl: libraryEnabled ? sameOriginUrl(origin, "/apps/lab_library/datasets") : "",
    modelsUrl: libraryEnabled ? sameOriginUrl(origin, "/apps/lab_library/models") : "",
  };
}

export function cloudFilesUrl(cloud: CloudDriveConfig, exchange = false): string {
  if (!cloud.enabled) return ''
  const path = '/apps/files/files' + (exchange ? '?dir=' + encodeURIComponent('/我的实验文件') : '')
  return sameOriginUrl(cloud.url, path)
}
