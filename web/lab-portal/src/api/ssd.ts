export type SSDSpaceStatus = "NOT_CONFIGURED" | "PENDING" | "PROVISIONING" | "READY" | "FAILED" | "SUSPENDED" | "UNAVAILABLE";
export interface SSDError { code: string; message: string; retryable?: boolean }
export interface SSDSpace {
  space_id: string;
  owner_id: string;
  status: SSDSpaceStatus;
  source_node?: string;
  namespace?: string;
  uid?: number | null;
  gid?: number | null;
  project_id?: number | null;
  desired_bytes: number | null;
  effective_bytes: number | null;
  used_bytes: number | null;
  free_bytes: number | null;
  last_error?: SSDError | null;
  revision: number;
  updated_at: string;
}
export type SSDTaskStatus = "PENDING" | "LEASED" | "READY" | "FAILED" | "CANCELLED";
export interface SSDTask {
  task_id: string;
  space_id: string;
  operation?: "provision" | "resize" | "sync";
  status: SSDTaskStatus;
  desired_bytes?: number | null;
  source_snapshot_at?: string | null;
  completed_at?: string | null;
  error_code?: string;
  error_message?: string;
  attempt?: number;
}
export type SSDSyncFrequency = "manual" | "hourly" | "daily" | "weekly";
export interface SSDSyncTask {
  task_id: string;
  space_id: string;
  status: string;
  trigger?: "manual" | "scheduled";
  requested_at: string;
  source_snapshot_at?: string | null;
  finished_at?: string | null;
  error_message?: string;
}
export interface SSDSyncSettings {
  enabled: boolean;
  frequency: SSDSyncFrequency;
  last_attempt_at?: string | null;
  last_success_at?: string | null;
  active_task?: SSDSyncTask | null;
}
export interface SSDSyncSettingsInput { enabled: boolean; frequency: SSDSyncFrequency }
