# lab-storage

当前新生个人盘由 [Policy](../lab-policy/README.md) 生成任务，[Runtime](../lab-runtime/README.md) 处理 Longhorn 卷、初始化和回执。先查[值班手册](../../docs/operations/RUNBOOK.md)确定卷和操作范围。这里的执行器与本地配额说明保留给早期存储后端和兼容测试，不能直接套用到现网 Longhorn 卷。

## Earlier executor design

Narrow, idempotent Home provisioning for the lab Coder platform. This service
owns exactly one thing: turning a trusted task (Coder user UUID + desired
quota) into a permanent POSIX/project identity, a hard-quota home directory and
a `Retain` PV/PVC pair. It makes no policy decisions and exposes no generic
command, path, UID, PVC or namespace input.

## Boundary with W2 and W3

```
W2  policy/approval  --(task_id, coder_user_id, username, quota_mib)-->  W1 executor
W3  namespace        --(Namespace u-<id32> with owner label)---------->  W1 verifies before PVC
W1  executor         --(uid, project_id, ns, claim, volume, state)---->  W2 records, W4 shows
```

- The caller cannot choose an identity: `uid`, `project_id`, `namespace`,
  `claim` and `volume` are allocated and persisted by this service.
- A user namespace must already exist **and** carry
  `resources.lab.internal/user-id = <id32>`; a missing or foreign namespace
  fails the task. W3 creates namespaces, this service never does.
- Quota changes for an existing account are refused: a static `Retain` PV
  carries the approved capacity, so growth/shrink is a reviewed maintenance
  step, not a side effect of a task.

## API

Transport: Unix stream socket (mode `0600`, root-owned directory). Callers must
present a peer UID from `allowedPeerUids` **and** the bearer token from
`tokenFile` (`hmac.compare_digest`). Bodies are capped at 4 KiB, must be JSON,
and reject duplicate keys, non-finite numbers and unknown fields.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/healthz` | liveness only |
| `POST` | `/v1/homes` | run/retry one provisioning task (idempotent by `task_id`) |
| `GET` | `/v1/homes/<coder_user_uuid>` | current state and trusted binding |

Request:

```json
{"task_id":"retry-01H...","coder_user_id":"585608ca-cffb-4ccd-a426-cec3-c4d5dd6e",
 "username":"jay1an","quota_mib":102400}
```

Response:

```json
{"task_id":"...","coder_user_id":"...","state":"READY","attempts":1,
 "error":null,
 "home":{"ready":true,"uid":10000,"gid":10000,"project_id":100000,
         "quota_mib":102400,"inode_limit":1000000,"mount_path":"/home/jay1an",
         "namespace":"u-5856...","claim":"home-5856...",
         "volume":"lab-home-5856...","reclaim_policy":"Retain"}}
```

Errors use `{"error":{"code":"...","message":"..."}}` with
`ACCESS_DENIED`, `INVALID_REQUEST`, `BINDING_CONFLICT`, `HOME_NOT_READY`,
`STORAGE_UNAVAILABLE`, `INTERNAL`. Error messages are sanitized: no paths,
credentials or caller input are echoed.

## Ordering and failure semantics

1. Load state under the executor file lock; validate the task.
2. Reserve the identity durably (lowest free UID ≥ 10000, lowest free project
   ID ≥ 100000 with all-zero usage). **Identities are never reused or deleted.**
3. Run the reviewed v1 storage contract (`scripts/storage/storage.py`):
   project flag → hard block/inode limits → read back → publish owner `0700`.
   Any interruption before the limits are read back leaves a root-owned empty
   directory, never a writable unlimited one.
4. Create-or-verify the PV/PVC pair from the same renderer the admin tooling
   uses, then wait for `Bound` with the expected capacity.
5. Mark `READY` and journal the event (append-only `journal.jsonl`).

A failure at step 4 keeps the identity and the prepared directory, marks the
task `FAILED` and the account `PREPARED`; retrying with the same `task_id`
resumes with the **same** UID, project ID and claim.

## State

`stateDir` is root-owned `0700`, outside tenant storage:

```
provisioning.json     version/identity, managed users, tasks, imported legacy bindings
executor.lock         cross-process allocation lock
journal.jsonl         append-only audit events (never contains credentials)
```

Back up `stateDir` and the storage registry together; restoring one without the
other changes identity. The service refuses state whose filesystem identity
does not match the configuration.

## Running it

```sh
install -d -m 0700 -o root -g root /etc/lab-storage /var/lib/lab-storage
install -m 0600 -o root -g root deploy/storage/executor.example.json /etc/lab-storage/executor.json
python3 -c 'import secrets;print(secrets.token_hex(32))' > /etc/lab-storage/token   # then chmod 600
lab-storagectl --config /etc/lab-storage/executor.json verify
lab-storagectl --config /etc/lab-storage/executor.json serve
```

A systemd unit must run it as root (the quota helper and `0700` homes require
it), with `NoNewPrivileges=yes`, `ProtectHome=read-only` except the storage
root, and no network namespace beyond the node. Installation is a **joint
acceptance** step: see `docs/reports/W1.md`.

## Tests

```sh
python3 -m unittest discover -s services/lab-storage/tests -t services/lab-storage/tests
```

Covers: idempotent retry, identity non-reuse after failure, no unlimited home on
quota failure, namespace ownership, conflicting existing objects, rejected
caller-supplied paths/IDs, legacy-binding import guard, socket/token auth and
request-size limits.


## Round 2 changes (ADR-002)

- **Names**: namespace `coder-u-<full canonical UUID>`, owner label
  `lab.example/owner-id=<full UUID>`, claim `home-<uuid32>`,
  volume `lab-home-<uuid32>`. The executor and the admin renderer share these
  constants; there are no prefix knobs to drift.
- **Namespace vs Home**: `namespace_ready` only means the W3 namespace exists
  with the expected owner label. `home_ready` requires directory + quota read
  back + a verified export + a Bound Retain claim.
- **NFS export**: when `nfsExport.enabled` is true the executor writes only its
  own fragment in `/etc/exports.d`, reloads with `exportfs -ra` and verifies
  `exportfs -v` before reporting HomeReady. `STATIC` means the pilot's existing
  export was verified out of band.
- **Quotas** arrive as `quota_bytes` from the Lab API and must be MiB-aligned;
  the executor stores MiB because the kernel quota is MiB-granular.
- **Display names** may contain uppercase, dots and underscores; username is
  never used to derive a path, claim or identity.
- **Task flow (v1.1)**: `lab_storagectl runner` calls the internal listener
  `POST /internal/v1/storage/tasks/claim` (`{worker_id,wait_seconds}`) and
  reports flat results to `/internal/v1/storage/tasks/{id}/report`. The endpoint
  must not contain the public `/api/v2/lab/platform` prefix. Lease attempts are
  persisted per task; stale results are never reported. The API never receives
  the Unix socket or root credentials.
  Schemas: `schema/storage-task.v1.json`, `schema/storage-result.v1.json`.
  Deployment: `deploy/storage/lab-storage-executor.service`,
  `deploy/storage/lab-storage-runner.service`,
  `deploy/storage/executor-rbac.yaml`.
- **PV/PVC idempotency** is compared against real API objects: server-added
  `claimRef.uid`/`resourceVersion` are ignored, quantities are compared in
  bytes (`1Gi` == `1024Mi`), access modes as sets, and a bound `claimRef.uid`
  must still match the live claim.
