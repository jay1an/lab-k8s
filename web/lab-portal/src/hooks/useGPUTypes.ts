import { useMemo } from "react";
import { usePortal } from "../portal/PortalProvider";
import { useAsync } from "./useAsync";
import type { GPUType } from "../api/environments";

export function useGPUTypes(): Map<string, GPUType> {
  const { api } = usePortal();
  const state = useAsync(async () => api.listGPUTypes(), [api]);
  return useMemo(() => new Map((state.data?.items ?? []).map((type) => [type.type_id, type])), [state.data]);
}
