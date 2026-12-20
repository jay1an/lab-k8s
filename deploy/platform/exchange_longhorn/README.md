# R50 independent Longhorn exchange volumes

This is a new, default-disabled candidate for an independent per-person Longhorn volume joining
Nextcloud "我的实验文件" and Coder `/exchange`. It does not modify old NFS exports, `/nas`,
home volumes, Documents, papers, datasets/models or old R49 generators.

## Interfaces

- `contract.py` validates the six-field binding (`storage_id` 32 lowercase hex, `coder_uuid`,
  `nc_uid`, `posix_uid`, `enabled`, `generation`), fixture pending/ready/revoked records,
  and emits:
  - independent StorageClass `lab-exchange-longhorn`: `driver.longhorn.io`, Retain, expansion,
    `numberOfReplicas: "2"`, `shareManagerNodeSelector: "lab.example/role:compute"`, ext4;
  - one static PVC `exchange-<storage_id>` in `coder-u-<coder_uuid>`, RWX, 10Gi
    (10737418240 bytes), `lab-exchange-longhorn`;
  - pending records with empty `pvc_uid`/`volume_handle`.
  Default candidate `enabled=false`; PVCs are candidates only. A ready recommendation requires
  `verify.py` and a real observation.
- `verify.py` requires the full fixture/observation structure: observed cluster source (not
  dry-run), PVC UID/phase/capacity/RWX/class, PV claimRef/UID/Retain/class, CSI
  `driver.longhorn.io` and matching `volumeHandle`, two healthy replicas on two distinct
  approved compute nodes (`lab-t4-01`, `lab-t4-02`), ready compute share-manager, and exact
  binding/generation/namespace/claim. Missing/failed checks return `publishable=false` and no
  ready record; pending/dry-run never schedules. Ready JSON to W2 is the verified `ready` field.
- `vault.py` uses AES-256-GCM from the reviewed `cryptography` library (no custom cipher):
  chunked authenticated encryption, encrypted manifest, no identity/get-person/file names or
  contents in plaintext backup paths or metadata. Backup only from controlled read-only
  snapshots or explicitly stopped sources; incomplete markers/`.part/.tmp/.lock` are refused.
  Snapshots retain the latest 14 bundles; `status` flags >30 hours stale or unreadable. Restore
  requires current enabled binding and stable identity, rejects wrong-person/cross-root/missing/
  duplicate/reordered/corrupt chunks, wrong key and existing targets; historical generation
  requires explicit + authorized flags. Failure leaves old bundles untouched and target hidden.
  32-byte key is supplied separately (`--key-file`), never stored in bundles/logs.
- `cli.py` exposes candidate, verify, backup, restore and status; `schedule/` contains a
  **disabled** systemd service/timer example with a placeholder `/bin/false` command. No live
  schedule, target, key, mount or deployment is installed.

## Tests

```sh
cd deploy/platform/exchange_longhorn
python3 -IB -m unittest discover -s tests -v
```

Synthetic fixtures are copied from the central `r50-exchange/fixtures.json`; no real accounts,
NAS, cluster, key or user data are used. Real two-node Longhorn scheduling, cross-node
consistency, quota, full-disk, share-manager, WebDAV/workspace integration, backup target and
off-site independent protection remain field validation items. The Longhorn default plaintext
backup is not accepted as this encrypted backup.

## R50-02 handoff contract

- `contract.candidate` accepts pending-only rows (`binding`, `namespace`, `pending`); legacy
  full fixture rows remain accepted. It emits PVC `metadata.labels["lab.example/owner-id"]` and
  `metadata.annotations["lab.example/exchange-storage-id"]` plus the existing storage-id and
  generation annotations.
- `verify.verify()` returns a flat nine-field `policy_observation` only when all checks pass:
  storage_id, coder_uuid, namespace, claim, posix_uid, capacity_bytes, generation, pvc_uid,
  volume_handle. On failure it returns `policy_observation: null`; pending/dry-run, disabled
  bindings, stale generations, wrong persons and incomplete observations never produce a
  submittable record.
- `cli.py verify --candidate ... --observation ...` derives the prospective ready record from
  the verified observation and pending candidate; `--storage-id` disambiguates multiple rows.
  A preexisting `--ready` remains optional for legacy inspection. The helper never requires an
  operator to invent future PVC UID/volume handle values.

## R50-03 initialization and backup execution

- The shared Longhorn volume layout is `files/` at the volume root, owned by the binding
  `posix_uid`/GID with mode `0700`. Root-level `lost+found` and `files` are the only allowed
  entries; the init path never changes permissions recursively.
- `bootstrap.py` validates the pending candidate and real PVC/PV/CSI/Ready observation, then
  emits a one-time **non-root** init Pod mounting the volume root at `/bootstrap` with the
  binding UID/GID, no service-account token, dropped capabilities and no privilege escalation.
  The Pod script creates `files` idempotently, refuses symlinks/wrong owner/wrong mode/unexpected
  entries and records trusted init evidence. `cli.py bootstrap-plan` emits this manifest;
  `cli.py bootstrap-init` is an offline-testable local implementation for isolated tests.
  This is coordinator-only work: students must never receive volume-root mount permission.
  `verify.verify()` now requires matching `observation.bootstrap` evidence and rejects missing,
  wrong-owner, wrong-mode or mismatched PVC/generation evidence; its existing ready output and
  nine-field `policy_observation` shape are unchanged.
- `execution.py` is the default-disabled backup entry: backup requires explicit enablement,
  verified stopped or snapshot state evidence, the volume's `files` subdirectory only, and a
  restricted 32-byte key file (regular, not symlink, no group/other bits). Missing key/state or
  wrong binding is refused. `restore_isolated` performs the authenticated restore to a new
  target, compares every restored digest, and refuses a target inside the original volume
  (never write back to the live volume). The old `Vault` API and encryption tests are retained.
- `schedule/backup_entry.py` is the offline-testable scheduler wrapper; it is disabled unless
  `LAB_EXCHANGE_BACKUP_ENABLED=true`. The service example sets that variable to false and still
  requires management-side mounts/secret/state wiring before enabling. Real automation still
  needs: PVC/PV attachment and stopped/snapshot proof, a secret-mounted restricted key file,
  independent target mount and retention/off-site copy, scheduler RBAC/CronJob, failure/30h
  alerts, and coordinator authorization for initialization and restore.

## R50-04 identity, preflight and consecutive backups

- `bootstrap.pod_plan` now requires the row and candidate to describe the exact same complete
  trusted binding, namespace, pending exchange record, claim, UID/GID and generation. A row
  edited to another UID can no longer produce a Pod against the original candidate; disabled,
  revoked, mixed, mismatched or missing fields are refused. Pending-only rows still work.
- Initialization preflight no longer returns a ready recommendation. `plan.expected` is only
  `{preflight_ok, problems, bootstrap_required}` and contains no `publishable`, `ready` or
  `policy_observation`. Only formal `verify` with matching real `observation.bootstrap`
  (including actual `lost_found.mode` captured from stat) can recommend ready. The init script
  reports the real `lost+found` mode instead of a hardcoded value.
- `execution.backup_once` now requires state evidence with `verified=true`, state
  `stopped`/`snapshot`, trusted `collector` (`coordinator`, `lab-control`, `lab-ops` or
  `admin-console`), and exact storage_id/coder_uuid/nc_uid/posix_uid/generation matching the
  binding. Missing fields, wrong person, old generation or untrusted collector are refused.
- A fixed `daily` snapshot is gone: `--snapshot`/the service entry defaults to a per-run unique
  ID; an explicit existing snapshot name is still refused rather than overwritten. The
  service uses the same `schedule/backup_entry.py` and `execution.backup_once` path; tests run
  two consecutive backups with the same target/key and restore each separately.
- The service keeps `ProtectSystem=strict` and allows writes only to the dedicated
  `/var/lib/lab-exchange-backup` target (`ReadWritePaths`), with the live source under
  `ReadOnlyPaths`; it remains disabled by default. Real execution still requires the
  management wiring listed above (mounts, restricted key/state, target, RBAC, alerts, off-site
  copy and coordinator authorization). A synthetic state-evidence sample is in
  `tests/state-evidence.example.json`.

## R50-05 image and deployment handoff

- `bootstrap.pod_plan` now follows the common interface: `nodeSelector:
  {lab.example/role: compute}`, no `nodeName`, `enableServiceLinks: false`, owner-id label,
  ephemeral-storage requests/limits 64Mi/128Mi, CPU/memory 100m/128Mi and 250m/256Mi, and only
  the single PVC mount `/bootstrap`. It emits exactly eight positional args
  (UID, GID, storage_id, claim, coder_uuid, pvc_uid, volume_handle, generation) and never
  writes a `command` override; the image entrypoint runs the packaged initialization code.
- The image must be supplied as an immutable `@sha256:<64 lowercase hex>` digest. Missing,
  tagged or malformed images are refused. `image/Dockerfile` and `image/build_offline.sh` show
  an offline build using an already-present trusted base digest; no network pull is performed.
  `bootstrap_entry.py` is the image entrypoint and calls the same `bootstrap.initialize` used by
  offline tests. `BOOTSTRAP_SCRIPT` remains as the coordinator trial-equivalent reference.
- Synthetic Pod sample: `tests/bootstrap-pod.example.json`; generate for W3 with:
  `python3 -IB cli.py bootstrap-plan --candidate <candidate.json> --row <pending-row.json>
  --observation <observation.json> --image lab.local/lab-exchange-bootstrap@sha256:<64 a>`
  (the 64-a image is test-only and must not be deployed).
- `schedule/lab-exchange-backup.service` is aligned with central c32f1400, keeping the
  coordinator Service section, `ProtectSystem=strict`, and only the dedicated target write
  path. `systemd-analyze verify` was run on both service and timer; stderr was empty.

## R50-09 stop-write evidence and single-account backup

- `stop_evidence.py` is a read-only adapter for fresh trusted management observations. It requires
  schema/verified, `state=stopped|snapshot`, trusted `collector`, UTC `observed_at` within 300s,
  exact six-field binding/generation, namespace, PVC/PV UID/claimRef/CSI/volumeHandle, healthy
  volume, no workspace/active pods, DAV retired, rebuild blocked, no orphan writers, only
  read-only `files` mounts, and a readable read-only `files` source matching UID/identity/path.
  Missing, stale, wrong-person/generation, volume-swap, writer, unblocked rebuild, failed
  observation or permission failures are refused. The adapter never stops/revokes anything.
- `execution.backup_once` invokes this adapter before encryption. A revoked binding with
  `phase=revoked` and `retained=true` may still be backed up with `allow_disabled`; current
  disabled restore stays refused. On unsafe/missing evidence the schedule entry reports
  `executed=false`, `status=skipped`, `alert=true` and exits nonzero without stopping workspace
  or revoking access. `execution.backup_status` reports last success time and a 30-hour alert.
- Default-off single-account sample: `tests/single-account-config.example.json` (`enabled=false`);
  full stop evidence sample: `tests/state-evidence.example.json`. Actual scheduling still needs
  management-side observation collection, mounts, restricted key, RBAC, target/off-site copy and
  alert delivery; tests use temporary synthetic files only.

## R50-10 independent volume anchor

- `stop_evidence.validate(observation, binding, source_path, anchor)` now requires an
  independent trusted anchor from `tests/anchor-ready.example.json` (Policy ready or controlled
  single-account config) or `tests/anchor-retained.example.json` (Policy retained record).
  The anchor fixes storage_id, coder_uuid, nc_uid, posix_uid, generation, namespace, claim,
  pvc_uid and volume_handle; it is never read from the observation. Missing anchors, wrong
  volume handles, or a same-name replacement whose entire observation (UIDs and handles) was
  changed while the anchor stayed at the base volume are rejected. `source.read_only` and the
  collector string are evidence claims, not proof of the mount: the caller must enforce the
  trusted management collector boundary and the independent anchor. Daily backup never stops
  a workspace or revokes access.
- `backup_once(..., anchor=...)`, the scheduler (`LAB_EXCHANGE_ANCHOR_FILE`), CLI
  `backup --anchor`, and isolated restore all require the anchor. A revoked retained binding
  can be backed up and isolated-restored only with the retained anchor plus explicit+authorized
  restore; a missing anchor is refused. New test call for the acceptance harness:
  `stop_evidence.validate(obs, binding, path, json.loads(anchor_file.read_text()))`.
  `tests/single-account-config.example.json` points to the independent anchor file and remains
  default disabled.

## R50-14 pilot minimum resources

The pilot LimitRange requires CPU 100m and memory 128Mi; the bootstrap Pod and its preflight
validator now both use one shared specification: requests CPU 100m, memory 128Mi,
ephemeral-storage 64Mi; limits CPU 250m, memory 256Mi, ephemeral-storage 128Mi. Lower requests
or higher limits are refused by `validate_pod_plan`; no LimitRange, admission or permission is
weakened. The bootstrap image and entrypoint script were not changed.
