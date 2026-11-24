# Longhorn pilot handoff (R21F)

- Longhorn **v1.13.0** official chart; requires Kubernetes >=1.34 (target 1.36.6).
- Chart cache: `/home/jay1an/coder/target/longhorn-r21/chart/longhorn-1.13.0.tgz`.
- Values: `values.yaml` (rendered offline under `helm template`; no cluster calls).
- StorageClass: `lab-home-longhorn`, provider `driver.longhorn.io`, Retain, expansion enabled,
  numberOfReplicas=1, dataLocality=disabled, fsType ext4, volumeBindingMode Immediate.
- Images: 13 entries in `image-list.txt`; **cached as per-image OCI layouts** under
  `/home/jay1an/coder/target/longhorn-r21/images/` (~1.4GB, no .part). Fixed with
  `fix-oci-layout.py`; `verify-oci-layout.py` reports 13 images/bad=[]; one layout imported by
  `buildah pull oci-archive` for validation. Node `ctr` import still pending.
- Init image: `lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76`,
  archive `/home/jay1an/coder/target-r15k/cpu-dev.oci.tar` (see HOST-PREP.md).

## CRD schema (validated against the rendered 1.13.0 chart)

- `snapshots.longhorn.io`:
  - spec: `volume` (source volume name), `createSnapshot`, `labels`.
  - status: `checksum`, `checksumCalculatedAt`, `children`, `creationTime`, `error`, `labels`,
    `markRemoved`, `ownerID`, `parent`, `readyToUse`, `requestedTime`, `restoreSize`.
- `backups.longhorn.io`:
  - spec: `snapshotName`, `backupMode` (full/incremental), `labels`, `backupBlockSize`,
    `syncRequestedAt`.
  - status: `backupCreatedAt`, `backupTargetName`, `compressionMethod`, `error`, `labels`,
    `lastSyncedAt`, `messages`, `newlyUploadDataSize`, `ownerID`, `progress`,
    `reUploadedDataSize`, `replicaAddress`.
  - The volume is derived from `snapshotName` (a snapshot of a volume); do not invent a
    volumeName field. For owner/task association use the `labels` map on Snapshot/Backup and
    the `RecurringJob` group/labels; the Longhorn controller sets `status.ownerID` to the
    controller instance, not the user.
- `recurringjobs.longhorn.io`:
  - spec: `task` (`snapshot`/`backup`), `cron`, `retain`, `retainAge`, `retentionPolicy`,
    `concurrency`, `groups`, `labels`, `name`, `parameters`.
  - status: `executionCount`, `ownerID`.
  - Planned policy: snapshots every 6h/retain 8, backups every 4h/retain ~84 (21 days),
    `allow-recurring-job-while-volume-detached=true`.
- RWX expansion observation: PVC `storage` request increases, Longhorn Volume CR
  `spec.size` matches target, status/conditions become ready, and the share-manager NFS mount
  reflects the new size; a PVC condition alone is not proof.

## Placement / data plane

- manager/driver/UI nodeSelector `lab.example/role=compute`; control must not host replicas.
- `defaultDataPath=/data/longhorn`; only nodes labeled
  `node.longhorn.io/create-default-disk=true` get a disk. On both compute nodes the path must
  be inside verified `/data` (UUIDs e69e…/c3e7…); mount loss fails, no root fallback.
- `lab-home-longhorn` sets `shareManagerNodeSelector: "lab.example/role:compute"` (Kubernetes
  labels, semicolon-separated `key:value` per Longhorn 1.13 RWX docs); control
  (`lab.example/role=management`) is excluded from share-manager scheduling. No Longhorn Node
  tag is used for this selector.
- Engine/replica pods are scheduled onto nodes with eligible disks; share-manager is created
  per RWX volume on a node with the volume's replica. This is runtime scheduling, not a chart
  template: verify with `kubectl get pods -n longhorn-system -o wide` after deployment and
  reject any control-node replica/share-manager/data pod.
- Longhorn settings/SC used: default replica count 1, dataLocality disabled, overprovision
  100%, minimal available 25%, backup target `nfs://10.0.0.179:/data/lab-longhorn-backup`.

## Backup target and control NAS

Control `/data` remains the temporary NAS. Export fragment `exports-fragment.example`:
`/data/lab-longhorn-backup` rw/no_root_squash to 10.0.0.213 and 10.0.0.110 (Longhorn writes as
root), `/data/lab-public` read-only/root_squash. Creating dirs/exports requires approval; no
cluster writes by W1.

## Node dependencies (not installed here)

open-iscsi (`iscsiadm`, `iscsid`), kernel `iscsi_tcp`, nfs client, multipath as required by the
official docs; V1 engine only for the pilot. Helm install/order:

```sh
helm upgrade --install longhorn /home/jay1an/coder/target/longhorn-r21/chart/longhorn-1.13.0.tgz \
  --namespace longhorn-system --create-namespace -f deploy/longhorn-pilot/values.yaml
kubectl apply -f deploy/longhorn-pilot/storageclass.yaml
```

These commands are for the operator after dependency/image import; they were not executed.
