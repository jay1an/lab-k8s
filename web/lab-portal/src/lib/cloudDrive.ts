export interface CloudDriveConfig {
  enabled: boolean;
  libraryEnabled: boolean;
  papersEnabled: boolean;
  url: string;
  datasetsUrl: string;
  modelsUrl: string;
  papersUrl: string;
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
 * - 论文归档独立默认关闭；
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
    return { enabled: false, libraryEnabled: false, papersEnabled: false, url: "", datasetsUrl: "", modelsUrl: "", papersUrl: "" };
  }
  const enabled = import.meta.env.VITE_CLOUD_DRIVE_ENABLED !== "disabled";
  if (!enabled) return { enabled: false, libraryEnabled: false, papersEnabled: false, url: "", datasetsUrl: "", modelsUrl: "", papersUrl: "" };
  const libraryEnabled = import.meta.env.VITE_CLOUD_LIBRARY_ENABLED !== "disabled";
  const papersEnabled = import.meta.env.VITE_CLOUD_PAPERS_ENABLED === "enabled";
  return {
    enabled: true,
    libraryEnabled,
    papersEnabled,
    url: origin,
    datasetsUrl: libraryEnabled ? sameOriginUrl(origin, "/apps/lab_library/datasets") : "",
    modelsUrl: libraryEnabled ? sameOriginUrl(origin, "/apps/lab_library/models") : "",
    papersUrl: papersEnabled ? sameOriginUrl(origin, "/apps/lab_papers/") : "",
  };
}
