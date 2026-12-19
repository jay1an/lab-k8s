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
