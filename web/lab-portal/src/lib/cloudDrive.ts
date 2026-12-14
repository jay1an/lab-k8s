export interface CloudDriveConfig { enabled: boolean; url: string }

/** 实验室网盘入口。真实入口已由 Coder 统一身份验证；部署可用环境变量关闭或覆盖。 */
export function cloudDriveConfig(): CloudDriveConfig {
  const raw = (import.meta.env.VITE_CLOUD_DRIVE_URL as string | undefined) || "https://cloud.lab.apple1ab.site/";
  if (import.meta.env.VITE_CLOUD_DRIVE_ENABLED === "disabled") return { enabled: false, url: "" };
  try {
    const url = new URL(raw);
    if (url.protocol !== "https:") return { enabled: false, url: "" };
    return { enabled: true, url: url.toString() };
  } catch {
    return { enabled: false, url: "" };
  }
}
