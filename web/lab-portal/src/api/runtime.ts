export type RuntimeStatus = 'fresh' | 'stale' | 'unavailable';
export interface RuntimeGPU {
  uuid: string;
  model?: string;
  memory_total_bytes?: number | null;
  memory_used_bytes?: number | null;
  utilization_percent?: number | null;
}
export interface WorkspaceRuntimeUsage {
  schema_version?: number;
  workspace_id: string;
  owner_id?: string;
  pod_name?: string;
  build_id?: string;
  collected_at?: string | null;
  cpu: {
    status: RuntimeStatus;
    limit_vcpu: number | null;
    usage_vcpu: number | null;
    usage_percent_of_limit: number | null;
  };
  memory: {
    status: RuntimeStatus;
    limit_bytes: number | null;
    used_bytes: number | null;
    includes_cache?: boolean;
  };
  gpus: {
    status: RuntimeStatus;
    items: RuntimeGPU[];
  };
}
