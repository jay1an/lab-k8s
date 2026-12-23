export type HomeBackupFrequency = "manual" | "hourly" | "daily" | "weekly";
export type HomeBackupState = "PENDING" | "RUNNING" | "READY" | "FAILED" | "LEASED";
export interface HomeBackupTask {
  backup_id: string;
  owner_id?: string;
  status: HomeBackupState;
  trigger?: "manual" | "scheduled";
  generation?: string;
  consistency_mode?: "snapshot" | "live_file_copy";
  source_snapshot_at?: string | null;
  completed_at?: string | null;
  files?: number;
  bytes?: number;
  error_code?: string;
  error_message?: string;
  created_at?: string;
  updated_at?: string;
}
export type HomeScheduledState = "unknown" | "success" | "failed" | "no_new_data";
export interface HomeScheduledBackup {
  platform_daily?: boolean;
  state: HomeScheduledState;
  observed_at?: string | null;
  completed_at?: string | null;
  last_success_at?: string | null;
  reason_code?: string | null;
}
export interface HomeBackupSettings {
  enabled: boolean;
  frequency: HomeBackupFrequency;
  target_configured?: boolean;
  target_state?: "READY" | "UNAVAILABLE" | string;
  last_attempt_at?: string | null;
  last_success_at?: string | null;
  last_confirmed_success_at?: string | null;
  scheduled?: HomeScheduledBackup | null;
  active?: HomeBackupTask | null;
  latest?: HomeBackupTask | null;
}
export interface HomeBackupStatus {
  items: HomeBackupTask[];
  active: HomeBackupTask | null;
  latest: HomeBackupTask | null;
}
export interface HomeBackupSettingsInput { enabled: boolean; frequency: HomeBackupFrequency }
