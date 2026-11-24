# R21H W2 handoff: claim, target, desired backup, dynamic PV

Product ref `82bfdee`; additive to `HANDOFF-R21G.md`.

## 1. Home backup claim

```http
POST /internal/v1/storage/home/backups/claim   (storage role)
{"worker_id":"w3-longhorn","backend_kind":"longhorn"}
```

- Queue joins `home_backups.owner_id = homes.coder_user_id` (real key).
- `PENDING` or expired `RUNNING`; one active per owner; attempt+1 and 10m lease.
- Empty: `200 {"task":null}`.
- Task fields remain `backup_id/owner_id/claim/volume/attempt/lease_id/worker_id/
  leased_until`; no lease/path in public DTO.

Report must include `attempt/lease_id/worker_id` matching the claim. READY requires
generation + `snapshot|live_file_copy` + completed_at; snapshot also source_snapshot_at.
READY sets last_success_at=completed_at; FAILED/PENDING do not change it. Wrong owner 403,
stale lease/attempt 409, same terminal replay idempotent.

## 2. Target configuration (startup env)

The real `cmd/lab-policy` reads `LAB_HOME_BACKUP_TARGET` and injects
`Server.HomeBackupTarget` at process start. Empty disables `POST /me/home/backups` with
503 and settings show `target_configured=false`, `target_state=UNAVAILABLE`. Non-empty
enables queue/settings (`target_state=READY`). This is startup config, not a per-request
field and not hard-coded.

## 3. Desired Home backup settings

`GET /internal/v1/runtime/desired-state` `user.home` now includes:

```json
{"backup_enabled":true,"backup_frequency":"daily"}
```

Read from `home_backup_settings` (default false/manual). W3 can create/update the standard
Longhorn RecurringJob from these; W2 does not run a second scheduler. PUT
`/me/home/backup-settings` then GET desired reflects the change.

## 4. Dynamic PV / init binding

Longhorn READY validation no longer requires `volume == lab-home-<uuid32>`.

- Requires logical `claim == home-<uuid32>`, non-empty dynamic `volume` (PVC volumeName/PV)
  and evidence `longhorn.pv_name` non-empty; `lab-home-longhorn`/`driver.longhorn.io`/RWX/
  Bound/capacity remain.
- If Home already has a volume, a different volume is rejected (no rebinding).
- If `/tasks/{id}/init` recorded `pvc_uid`, final READY `longhorn.pvc_uid` must equal it;
  wrong/missing instance is 409. Wrong owner/claim still rejected.
- Dynamic PV name (e.g. `pvc-<uuid>`) is expected; static PV naming is not required.

## 5. W3 notes

- Send attempt/lease/worker from claim in backup report (R21G already requested).
- W3 can use any dynamic PV name; report the PVC `volumeName` as `volume` and the PV name in
  `longhorn.pv_name`. Init PVC UID should be the same claim instance.
- No public endpoint sets initialized; init route remains `/internal/v1/storage/tasks/{id}/init`.
