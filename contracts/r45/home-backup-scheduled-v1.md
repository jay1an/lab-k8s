# Home scheduled-backup snapshot v1

Additive to R21H. One request is the final `Evaluate` result of one scan, not a raw
Longhorn object. Manual claim/report, `active`, `latest` and top-level
`last_success_at` keep their current meaning. No raw run ordering is done by Policy.

## Storage -> Policy

`POST /internal/v1/storage/home/backups/observations` (storage role only)

```json
{
  "owner_id": "UUID",
  "run_id": "scheduled:<job_name>:<backup_uid>|null",
  "job_name": "lab-home-<uuid-no-dashes>",
  "pvc_uid": "PVC-UID",
  "volume": "current PV name",
  "state": "success|failed|no_new_data|unknown",
  "reason_code": "longhorn_backup_completed|longhorn_backup_failed|longhorn_reports_no_new_data|unknown",
  "observed_at": "RFC3339 scan time",
  "completed_at": "RFC3339|null",
  "backup_uid": "string|null",
  "backup_name": "string|null"
}
```

Rules:

- `run_id` may be null/empty when no reliable run identity exists; never invent one.
- success: `run_id == scheduled:<job_name>:<backup_uid>`, `backup_uid`/`backup_name`/
  `completed_at` required, `completed_at <= observed_at`.
- failed: reason exactly `longhorn_backup_failed`. With a backup UID, use the same
  run ID format as success. Without a backup UID, omit the run ID or leave it empty.
- no_new_data: reason exactly `longhorn_reports_no_new_data`; no `backup_uid`,
  `backup_name`, `completed_at`; run_id must be empty.
- unknown: reason exactly `unknown`; run_id and backup fields empty; never advances success.
- owner Home must be READY; `volume` must equal `homes.volume_name` (PV name);
  `pvc_uid` must equal `homes.init_pvc_uid`; missing/mismatch is rejected, no guessed owner.
- `observed_at` is the scan time. Older snapshot → 409 `stale_observation`; same time same
  payload → 200 `accepted:false`; same time contradictory payload → 409
  `conflicting_observation`. A newer snapshot replaces the current status.
- success updates `last_success_at` only when its completed time is newer; failed/no_new_data/
  unknown never clear or advance it.
- cross owner/volume mismatch 403/409; no raw error, volume, PVC UID in public.

Response:

```json
{"owner_id":"UUID","run_id":"...","accepted":true,"state":"success",
 "observed_at":"...","last_success_at":"..."}
```

## Member settings increment

`GET /api/v2/lab/platform/me/home/backup-settings` adds:

```json
{
  "scheduled": {
    "state": "unknown|success|failed|no_new_data",
    "observed_at": "RFC3339|null",
    "completed_at": "RFC3339|null",
    "last_success_at": "RFC3339|null",
    "reason_code": "stable enum|null"
  },
  "last_confirmed_success_at": "RFC3339|null"
}
```

- No snapshot → `state:"unknown"` and null times; never infer from plan/schedule/one
  `lastBackupAt`.
- `scheduled.last_success_at` is the latest confirmed scheduled success; a later failure
  does not erase it.
- `last_confirmed_success_at` = max(manual `last_success_at`, scheduled success).
- Existing `active`/`latest` remain manual tasks. No PVC UID, volume, job, backup UID or
  raw error is exposed.

## Evidence limits

Policy verifies owner/Home, `volume_name` and `init_pvc_uid`. `pvc_uid`/job/run/state are
storage-attested; Policy cannot independently query Kubernetes. Missing evidence must block
the report, not guess.
