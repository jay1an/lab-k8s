# Home storage observations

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

The observers reuse the controller's claim, PV, Longhorn volume, recurring
job and backup readers. The placement reader also needs `list` on
`replicas.longhorn.io` in the Longhorn namespace. The
[release check](../../../../scripts/operations/r71/location_access.py) verifies
the namespaced grant to the existing Runtime service account. No observer
modifies a Kubernetes object or accesses the NAS.

## Resolved snapshot

`BuildObservation(job, volume, backups, observedAt)` runs one `Evaluate` for
the whole scan and returns exactly one `Observation`:

- `owner_id`, `pvc_uid`, `volume` come from the immutable current binding;
  `volume` is `Binding.PVName`, never the shortened Longhorn CR name.
- `job_name` is the Runtime RecurringJob name; `run_id` is only
  `scheduled:<job_name>:<backup_uid>` when a real backup UID exists.
- `observed_at` is the scan time, not a completion time.
- Success requires a backup UID/name and a valid completion time; otherwise it
  degrades to `unknown` with no run identity.
- Failed uses only `longhorn_backup_failed`, no raw error. No-new-data uses only
  `longhorn_reports_no_new_data` and has no backup identity. Unknown has no run
  identity and fixed reason `unknown`.
- Unverifiable owner/binding returns an error and no observation.

See `testdata/snapshot-success.json`, `snapshot-unknown.json`, and
`snapshots-sequence.json` (multiple scans delivered in order; Policy, not this
parser, decides whether a snapshot is stale/conflicting).

`BuildObservation` also requires `job_name == lab-home-<owner UUID without dashes>`,
`Binding.Volume == Volume.Name`, the current group selected, and a trusted owner;
otherwise it returns an error and sends nothing. `observed_at`/`completed_at` use
UTC microsecond precision; a completion later than the scan is not success.

## Scheduled backup collector

`Collector.Scan` reads the current PVC/PV/Longhorn volume/RecurringJob and lists
Backup objects through a fakeable `KubeReader`. It derives the stable job name and
the owner+PVC-UID group, requires the current volume to carry that group, then calls
`BuildObservation` once and sends exactly one `Reporter` POST to
`/internal/v1/storage/home/backups/observations`.

- A read error, missing/inconsistent owner/PVC/PV/volume/job binding, or wrong
  group returns an error and sends nothing, so a partial scan cannot overwrite the
  last Policy snapshot.
- A successfully read empty Backup list is a trusted scan and may produce an
  `unknown` snapshot with no run identity.
- Manual same-volume backups and old-volume records are filtered by the parser.
- Retries reuse the caller's scan time; HTTP 409/503 is propagated, not swallowed.
- `HTTPReporter` requires an explicit storage bearer token; it has no runtime-token
  fallback and never logs response bodies.

Collector binding rules:

- Shortened Longhorn names are accepted only from exactly one candidate whose
  `status.kubernetesStatus` namespace/PVC/PV all match the current binding.
  Multiple candidates, or any provided binding field that contradicts the
  current PVC/PV/namespace, abort the scan.
- `ListObjectsPresent` distinguishes a successful empty `items: []` from
  `items: null`/missing. The latter is a read failure and sends nothing; only an
  explicit empty array may produce an `unknown` snapshot.
- The Status→PV/PVC matching is intentionally kept equivalent to the
  controller's Home recurring selection; controller tests remain unchanged.

## Opt-in Runtime loop

The default scope contains ready Homes in `Owners` with a personal automatic
schedule. The lab daily option includes the ready Homes without that schedule.
It extends the owner list to validated managed enrollments only when
`LAB_RUNTIME_MANAGED_STUDENTS=true`. The leader observes backup receipts and
placement in independent serial loops. Neither loop creates a task, changes a
schedule or triggers a backup.

Runtime flags (default off):

```text
--home-backup-observe-enabled=false
--home-backup-observe-owners=<comma-separated owner UUIDs>
--home-backup-observe-interval=5m
# LAB_HOME_BACKUP_OBSERVE_ENABLED=1 enables observation.
# LAB_HOME_BACKUP_OBSERVE_OWNERS supplies the scope. The interval is CLI-only.
```

Enabling requires controller/all mode, an explicit owner scope, a storage-only
policy URL and storage token file. A missing/incomplete config refuses startup.
Only the lease holder starts the loop. Losing the lease cancels the scan.
The loop is independent of workspace reconcile and manual backup tasks, so a
slow scan/409/503 cannot block start/stop or manual backup. It exits on context
cancellation. To disable observation, restart
with --home-backup-observe-enabled=false. Clearing the scope while enabled
prevents Runtime startup. Reader errors leave the last Policy snapshot intact
and the loop retries on the next round.

## Lab-wide daily schedule

For explicitly scoped, ready users with no custom automatic schedule, the leader
can observe the existing `coder-home-daily` group via
`LAB_HOME_BACKUP_OBSERVE_DAILY=1` and the existing observer switch and owner
list. A custom schedule keeps the original per-owner reporting path. The
observer only reads. It cannot enqueue, enable, disable or change backups.

The shared job name does not identify the owner. A record must match the live
claim owner, claim UID, PV and CSI handle, the lab Home storage class, NAS
target, volume binding, group and both copies of KubernetesStatus in the
backup. The PV name sent to Policy can differ from the Longhorn handle. Policy
rechecks the current volume and initialized claim UID before publishing a
result. A completed snapshot also needs full progress, matching sizes and
consistent times. A missing or ambiguous record cannot confirm a backup.

After expansion Longhorn retains older restore points at their original
capacity. Keep those records in time order with state unknown. They cannot
prove completion at the new size or hide a newer full-size run. A completed
record with a missing identity, invalid binding, corrupt size, larger capacity
or impossible timestamp still fails validation. No backup is resized or
deleted. To replay current metadata without posting to Policy, run
`python3 -IBu scripts/review/live_daily.py` from the repository root on the
operator host. This uses the read-only cluster context and a local Go test
binary. It checks observations only, not file recovery.

## Replica placement

When daily observation is enabled, the leader refreshes placement every
minute for the same members. Each round has 25 seconds and each report at
most 3 seconds. All owners share four fresh lists of claims, PVs, Longhorn
volumes and replicas. A healthy attached volume requires running replicas.
A detached volume can have stopped replicas. Require the full replica set,
matching owner references, disk and node labels, and no rebuild or failure.
The stored data node can differ from the node running the workspace.

Only the location and its sample time go to
`/internal/v1/storage/home/observations`. A failed check leaves the last
timestamp in place. The portal and `labctl.py doctor` consider locations
older than two minutes stale. Usage and backup times have separate sources.
For a read-only comparison with current cluster objects, use
`python3 -IBu scripts/review/live_daily.py --locations`.
