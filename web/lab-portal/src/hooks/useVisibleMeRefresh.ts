import { useEffect } from "react";
import { usePortal } from "../portal/PortalProvider";

/** 仅在页面可见时温和刷新本人 /me；隐藏页停止，恢复可见/焦点时立即刷新一次。 */
export function useVisibleMeRefresh(intervalMs = 60_000): void {
  const { reload } = usePortal();
  useEffect(() => {
    if (typeof document === "undefined") return;
    let timer: ReturnType<typeof setInterval> | null = null;
    let lastRefresh = 0;
    const tick = () => {
      if (document.visibilityState !== "visible") return;
      const now = Date.now();
      if (now - lastRefresh < 5000) return;
      lastRefresh = now;
      reload();
    };
    const start = () => {
      if (timer !== null) return;
      timer = setInterval(tick, intervalMs);
    };
    const stop = () => {
      if (timer !== null) clearInterval(timer);
      timer = null;
    };
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        tick();
        start();
      } else {
        stop();
      }
    };
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("focus", tick);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("focus", tick);
    };
  }, [reload, intervalMs]);
}
