# R21 Longhorn Home handoff (W2 -> W3/W4)

`backend.kind=longhorn` is a new Home backend. Existing NAS/Home status codes and CPU
authorization stay unchanged. Public JSON is additive.

## Public (existing endpoints, additive fields)

`GET /api/v2/lab/platform/me/home` and admin GET/POST `/admin/users/{id}/home`.

```json
{
  "coder_user_id": "uuid",
  "status": "NOT_CONFIGURED|PENDING|PROVISIONING|READY|FAILED",
  "quota": {"configured": true, "hard_limit_bytes": 1073741824, "used_bytes": null,
            "requested_bytes": 2147483648, "enforce": "longhorn"},
  "backend": {"kind": "longhorn", "namespace": "coder-u-...", "claim": "home-...",
              "volume_name": "home-...", "storage_class": "lab-home-longhorn",
              "csi_driver": "driver.longhorn.io", "uid": 10001, "gid": 10001,
              "project_id": null, "registered_at": "..."},
  "last_error": null,
  "provision_task_id": null,
  "updated_at": "..."
}
```

- `quota.hard_limit_bytes` is last confirmed actual capacity; `requested_bytes` is the
  approved target while PENDING/PROVISIONING (resize in progress). Never treat requested
  as effective.
- `used_bytes` is `null` when trusted file usage is unknown; Longhorn snapshot/physical
  usage is not file usage.
- Admin POST body: `{"requested_bytes": <MiB-aligned>, "backend_kind": "longhorn"}`.
  Same body on an existing READY Home requests grow-only resize; shrink is 409.
- Longhorn does not require `project_id`, project quota, or NFS export evidence; UID/GID
  and immutable owner UUID remain required.

## Internal observation (W3 -> Policy)

`POST /internal/v1/storage/tasks/{task_id}/report` (existing storage role) keeps task
lease/attempt/owner fencing. For `backend_kind=longhorn`, READY evidence uses:

```json
{
  "task_id": "...", "coder_user_id": "...", "namespace": "coder-u-...",
  "attempt": 1, "lease_id": "...", "worker_id": "...", "status": "READY",
  "claim": "home-...", "volume": "home-...",
  "uid": 10001, "gid": 10001, "project_id": null,
  "hard_limit_bytes": 1073741824, "used_bytes": null,
  "enforce": "longhorn", "namespace_ready": true, "home_ready": true,
  "backend_kind": "longhorn",
  "longhorn": {
    "storage_class": "lab-home-longhorn", "csi_driver": "driver.longhorn.io",
    "pvc_uid": "uuid", "pv_name": "pvc-...", "access_mode": "RWX", "bound": true,
    "capacity_bytes": 1073741824, "filesystem": "ext4"
  }
}
```

- `backend_kind` plus `longhorn.bound/capacity_bytes/pvc_uid/pv_name/access_mode` are
  required for READY; capacity must equal the confirmed target.
- NamespaceReady must be observed before the claim is created; HomeReady requires
  Bound PVC with owner/UID match. Do not report physical Longhorn usage as `used_bytes`.
- Wrong owner/revision/lease/PVC/capacity/namespace is 409 and does not mutate Home.
- `FAILED` keeps the previous successful capacity/used/backup time.

## Backup observation (existing sync semantics reused)

Use `sync-settings`/`sync` with the Home backend's own backup target. Status mapping:

```json
{"state":"PENDING|RUNNING|READY|FAILED","last_success_at":"...",
 "generation":"gen-...","consistency_mode":"snapshot|live_file_copy",
 "completed_at":"...","files":0,"bytes":0,"error":null}
```

`last_success_at` advances only when a published backup generation is confirmed; start/
failure never changes it. NAS/control backup target is configured server-side; clients
never send arbitrary paths. No automatic sync is enabled by default.

## Fixtures

`home-longhorn-ready.json`, `home-longhorn-pending.json`, `home-longhorn-resize.json`,
`home-longhorn-failed.json`, `longhorn-report-ready.json`, `longhorn-report-failed.json`.
All values synthetic; no real PVC/Secret/path.
