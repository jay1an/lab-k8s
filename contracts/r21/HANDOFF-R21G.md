# R21G W2 handoff: Home backup claim, init, initialized desired

Product ref **`6f5fa9b`**. Routes are on the internal listener, storage role token only.

## 1. Home backup claim

```http
POST /internal/v1/storage/home/backups/claim
Authorization: service storage (internal listener)
{"worker_id":"w3-longhorn","backend_kind":"longhorn"}
```

- `backend_kind` defaults to `longhorn`; only Longhorn Home jobs are claimable.
- Empty queue: `200 {"task":null}`.
- Claimed task (exact JSON; W3 `HomeBackupTask` fields align):

```json
{"task":{
  "backup_id":"uuid","owner_id":"uuid","claim":"home-<uuid32>",
  "volume":"home-<uuid32>","attempt":1,"lease_id":"uuid",
  "worker_id":"w3-longhorn","leased_until":"2026-11-24T12:10:00Z",
  "status":"RUNNING","trigger":"manual","generation":"",
  "consistency_mode":"","source_snapshot_at":null,"completed_at":null,
  "files":0,"bytes":0,"error_code":"","error_message":"",
  "created_at":"...","updated_at":"..."
}}
```

- Queue is `PENDING`, or `RUNNING` with `lease_until < now` (expired retry); each claim
  increments attempt and mints a new lease (10 minutes). One active job per owner.

## 2. Backup report (fenced)

```http
POST /internal/v1/storage/home/backups/{backup_id}/report
{"owner_id":"uuid","attempt":1,"lease_id":"uuid","worker_id":"w3-longhorn",
 "status":"READY","generation":"longhorn/home-backup-...",
 "consistency_mode":"snapshot","source_snapshot_at":null,
 "completed_at":"...","files":0,"bytes":0}
```

- Must match job owner, attempt, lease, worker and live lease; otherwise 409.
- READY requires generation, mode `snapshot|live_file_copy`, completed_at; snapshot mode
  requires source_snapshot_at. READY sets `last_success_at=completed_at`.
- PENDING/RUNNING/FAILED never move `last_success_at`. Terminal same-result replay is
  idempotent; different terminal result 409; wrong owner 403.
- W3's current `ReportHomeBackup` map does not send `attempt/lease_id/worker_id`; add them
  from the claimed task before deploying this ref, otherwise 409 by design.

## 3. Home initialization evidence

Required before W3 treats Home as READY; W2 does not auto-initialize.

```http
POST /internal/v1/storage/tasks/{task_id}/init   (storage role)
{"owner_id":"uuid","attempt":1,"lease_id":"uuid","pvc_uid":"uuid",
 "uid":10001,"gid":10001}
```

- Uses the **Home storage task** lease/attempt (same claim route as Home).
- Validates owner, task lease, live lease, registered `home_identities` uid/gid and
  `pvc_uid` non-empty; writes homes.initialized/initialized_at/init_pvc_uid/init_uid/gid.
- No public endpoint can set initialized. Missing/mismatched identity/lease 409.
- Desired-state `user.home.initialized` is then true. W3 can report the final Home task
  READY in the same reconcile; init evidence and final READY are separate writes.

## 4. Pending desired and identity (unchanged from R21F)

- Pending Home has `backend_kind/storage_class/csi_driver/requested_bytes/namespace/claim`;
  `quota.home_storage_bytes` uses open task target, not old budget.
- `POST /internal/v1/storage/home/identities` (storage role) registers uid/gid/linux_username.
  Same values idempotent; any changed UID/GID/username for an owner is 409.

## 5. Backup target/status

`GET /me/home/backup-settings` returns `target_configured`, `target_state`
(`READY`/`UNAVAILABLE`), active/latest; target comes from
`LAB_HOME_BACKUP_TARGET` controlled configuration. If unset, POST `/me/home/backups`
returns 503 UNAVAILABLE and does not queue. It is not permanently hard-coded.

Public DTO remains `active`, `latest`, `items`, `backup_id`; no lease/path/token exposed.

## 6. W3 action items

1. Add `attempt/lease_id/worker_id` to backup report (from claim response).
2. Call `/internal/v1/storage/tasks/{task_id}/init` after PVC/permissions init; include
   real `pvc_uid` and registered uid/gid, then continue normal Home task READY.
3. Map auto freq to Longhorn RecurringJob; W2 stores settings only.
