export type RuntimeStatus = 'fresh' | 'stale' | 'unavailable';
export interface RuntimeGPU {
  status?: RuntimeStatus;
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
  build_id?: string | null;
  agent_id?: string | null;
  pod_name?: string;
  status?: RuntimeStatus;
  source?: string;
  collected_at?: string | null;
  spec?: { cpu_millicores: number; memory_bytes: number } | null;
  cpu: { status: RuntimeStatus; limit_vcpu: number | null; usage_vcpu: number | null; usage_percent_of_limit: number | null };
  memory: { status: RuntimeStatus; limit_bytes: number | null; used_bytes: number | null; usage_includes_cache?: boolean; includes_cache?: boolean };
  gpus: RuntimeGPU[];
  gpus_status?: 'none' | 'fresh' | 'stale' | 'unavailable';
  disk?: { status: RuntimeStatus; path?: string; volume?: string; total_bytes?: number | null; used_bytes?: number | null; available_bytes?: number | null };
}
