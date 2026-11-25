# R22 Home pilot execution inputs (W2)

Fill `r22-pilot-input.json` from actual IdP/Coder creation; run
`python3 r22-preflight.py r22-pilot-input.json`. A synthetic/template file must return
REFUSED and no request is sent.

Sequence (admin bearer/session through existing protected input; never argv/log):

1. Create two **new** OIDC users in the candidate IdP/Coder; allow normal Coder login so
   Policy `EnsureSubject` sees them. Record their real Coder UUIDs; do not reuse old UUIDs.
2. `PATCH /api/v2/lab/platform/admin/users/<uuid>` with `limits` exactly as in the input:
   A 2000m/4GiB/2ws/GPU0/scratch0/Home 1GiB; B 1000m/2GiB/1ws/GPU0/scratch0/Home 2GiB. Per-workspace spec for both: 1000m/2GiB/GPU0/scratch0; A must be able to run two such workspaces (2×2GiB=4GiB total), B one.
   Existing users untouched.
3. `POST /internal/v1/storage/home/identities` (storage role) for each:
   `{owner_id,uid,gid,linux_username}` from trusted POSIX registration. Same-value retry is
   idempotent; changing values is 409.
4. Wait for the normal Runtime Namespace projection to make `namespace_status.ready=true`.
   Do not create a Home or mark READY.
5. `POST /api/v2/lab/platform/admin/users/<uuid>/home`
   `{"requested_bytes":..., "backend_kind":"longhorn"}`.
   Verify `GET /api/v2/lab/platform/me/home` (member) and
   `GET /internal/v1/runtime/desired-state`: Longhorn fields/requested target appear, actual
   `hard_limit_bytes/used_bytes` remain null/not Ready.
6. W3 claims Home task (`backend_kind:"longhorn"`), performs PVC + controlled init, calls
   `/internal/v1/storage/tasks/{id}/init` with real pvc_uid/uid/gid, then reports final Home
   READY. Only then member becomes READY.
7. Cross-owner checks: A must not GET/PATCH B home (403/404), and A's
   `/me/home/backups` never shows B's jobs. Admin endpoints remain admin-only.
8. Backups: existing `LAB_HOME_BACKUP_TARGET` is only policy status. Longhorn target
   selection must be `nas-main` on the Volume; W1/W3 verify. Do not switch production
   default or old target in this run. A successful READY updates last_success; failed/queued
   does not.

Stop if any UUID/UID/GID/username is missing, if preflight refuses, or if backup target is
not verified on the actual Volume.
