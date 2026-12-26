export const PORTAL_REFRESH_EVENT = "lab-portal:refresh";

/** 写操作成功后统一失效挂载中的数据与本人摘要；不卸载表单/页面。 */
export function refreshPortalData(): void {
  window.dispatchEvent(new Event(PORTAL_REFRESH_EVENT));
}

/** 磁盘就绪时个人摘要已经刷新，只需通知依赖它的页面。 */
export class ProfileReady extends Event {
  constructor() {
    super(PORTAL_REFRESH_EVENT);
  }
}
