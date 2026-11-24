# R21F W2 handoff: pending desired, identity, task isolation, Home backup

Product ref `ecfaad7`. Additive to `HANDOFF.md`; no W3/W4 package changes.

## 1. Pending Longhorn desired-state

`GET /internal/v1/runtime/desired-state` `user.home` (before Home READY):

```json
{"claim":"home-<uuid32>","namespace":"coder-u-<uuid>","backend_kind":"longhorn",
 "storage_class":"lab-home-longhorn","csi_driver":"driver.longhorn.io",
 "requested_bytes":1073741824,"hard_limit_bytes":null,"used_bytes":null,
 "enforce":"longhorn","uid":10001,"gid":10001,"ready":false}
```

`quota.home_storage_bytes` is `max(actual, open-task target)`; it is **not** taken from an
old budget. `requested_bytes` is the approved target for the pending PVC, not effective
capacity. After READY, `home_storage_bytes` is the confirmed `hard_limit_bytes`; a grow
in progress uses max(target,current actual), a shrink request remains at old actual.

`backend_kind/storage_class/csi_driver/namespace/claim` appear immediately after admin
POST `/home` with `{"requested_bytes":N,"backend_kind":"longhorn"}`.

## 2. Stable identity

Before claim creation, register once through internal storage role:

```http
POST /internal/v1/storage/home/identities
Authorization: service storage token
{"owner_id":"<uuid>","uid":10001,"gid":10001,"linux_username":"shortname"}
```

- uid/gid must be platform IDs (>=10000, not 65534); `linux_username` is the stable short
  Coder username, unique. Policy persists it in `home_identities`; ordinary users cannot
  call this endpoint and cannot submit uid/gid through public API.
- If no identity exists, Home can still be PENDING/Namespace-only but **must not be
  reported READY**; UID/GID in ready evidence must equal the registered values.
- W3 must not choose 10001 by convention or hash usernames; use an existing unified POSIX
  registration and POST it once.

## 3. Storage task backend isolation

`POST /internal/v1/storage/tasks/claim` body adds optional `backend_kind`:

- absent/`""`: only legacy NAS tasks (`homes.backend_kind <> 'longhorn'`)
- `"longhorn"`: only Longhorn tasks
- Other values: no matching old/longhorn task.

Lease/attempt/owner/namespace fencing is unchanged. Longhorn executor must send
`backend_kind:"longhorn"`; old NAS executor must not.

## 4. Home backup API

`GET/PUT /me/home/backup-settings` and `POST /me/home/backups` (CSRF/identity as existing
public endpoints), plus:

`GET /me/home/backups` -> `{"items":[...],"active":<job|null>,"latest":<job|null>}`.

Job:

```json
{"backup_id":"uuid","owner_id":"uuid","status":"PENDING|RUNNING|READY|FAILED",
 "trigger":"manual|scheduled","generation":"gen-...","consistency_mode":"snapshot|live_file_copy",
 "source_snapshot_at":"...","completed_at":"...","files":0,"bytes":0,
 "error_code":"","error_message":"","created_at":"...","updated_at":"..."}
```

Settings GET includes `target_configured`, `target_state` (`UNAVAILABLE` until a controlled
target is configured), `active`, `latest`. `last_success_at` advances only on READY, using
the producer `completed_at`; PENDING/RUNNING/FAILED never change it.

Internal report:

```http
POST /internal/v1/storage/home/backups/{backup_id}/report
{"owner_id":"...","status":"READY","generation":"gen-...","consistency_mode":"snapshot",
 "source_snapshot_at":"...","completed_at":"...","files":1,"bytes":123,
 "error_code":"","error_message":""}
```

Ready requires generation/mode/completed_at (snapshot requires source time). Duplicate
manual requests return the same active job; wrong owner 403; terminal replay same result
idempotent; terminal conflict 409. Auto frequency is W3's mapping to Longhorn
RecurringJob; W2 does not run a second file-sync timer.
