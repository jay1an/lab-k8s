export const PORTAL_REFRESH_EVENT = "lab-portal:refresh";

/** 写操作成功后统一失效挂载中的数据与本人摘要；不卸载表单/页面。 */
export function refreshPortalData(): void {
  window.dispatchEvent(new Event(PORTAL_REFRESH_EVENT));
}
