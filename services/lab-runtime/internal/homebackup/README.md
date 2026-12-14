# Home scheduled-backup evidence parser

`Evaluate(job, volume, backups)` is pure parsing. It never calls Kubernetes,
Policy, or Longhorn. It returns `success`, `failed`, `no_new_data`, or `unknown`.

## Association fields and source

| Field | Source |
| --- | --- |
| task/job | `RecurringJob.metadata.name` (stable `lab-home-<owner32>`) |
| owner | `RecurringJob.metadata.labels["lab.example/owner-id"]` |
| selector group | `RecurringJob.spec.groups[]` |
| current volume | `Volume.metadata.name` selected by the current group |
| current PVC UID | `PersistentVolumeClaim.metadata.uid` (mandatory) |
| PVC/PV binding | `Volume.status.kubernetesStatus` namespace / pvcName / pvName, cross-checked against the PVC/PV |
| backup owner | `Backup.status.labels["lab.example/owner-id"]` or owner label; must equal job owner |
| backup attribution | `Backup.spec.labels["RecurringJob"]` must equal the job name |
| backup volume | `Backup.status.volumeName` (fallbacks accepted by the caller mapping) must equal the current volume |
| run state | `Backup.status.state`/error |
| run time | `Backup.status.backupCreatedAt` only; `lastSyncedAt` is sync time, not completion |
| snapshot | `Backup.spec.snapshotName`/status snapshot name |

Manual same-volume backups lack the `RecurringJob` label and are excluded.
Another user's job/another volume/old disk is excluded. Missing evidence remains
`unknown`; a schedule, a lone `lastBackupAt`, or absence of a new snapshot is
never treated as success or no-new-data.

## State rules

- `Completed`/`Success` + valid completion timestamp → success.
- `Error`/`Failed` or non-empty error → failed.
- Explicit `NoNewData`/no-new-data state only → no-new-data; generic `Skipped` is unknown.
- Missing PVC UID, current-binding volume mismatch, missing job/backup owner,
  no matching backup, generic skipped/pending/unknown state → unknown. Duplicate observations of the same backup UID/name
  are grouped by UID; the latest `observed_at` (then completion time) wins
  when statuses arrive out of order. `lastSyncedAt` never orders different runs.

## Minimum read-only RBAC

`recurringjobs`, `volumes`, and `backups`: `get/list/watch`; no create, update,
patch, or delete. Policy/controller wiring is not changed in this round.

The parser is tested only with synthetic objects. Physical Longhorn 1.13 backup
events, actual status label placement, and a real scheduled run require a trial
volume before claiming backup success.
