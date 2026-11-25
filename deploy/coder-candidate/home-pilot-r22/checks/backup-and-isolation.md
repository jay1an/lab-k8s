# R22 backup/isolation checks (operator; prepare only)

## Actual Home volume target

```sh
NS=coder-u-<A-uuid>; CLAIM=home-<A-uuid32>
PV=$(kubectl -n "$NS" get pvc "$CLAIM" -o jsonpath='{.spec.volumeName}')
HANDLE=$(kubectl get pv "$PV" -o jsonpath='{.spec.csi.volumeHandle}')
kubectl -n longhorn-system get volumes.longhorn.io "$HANDLE" \
  -o jsonpath='{.spec.backupTargetName}{"\n"}'        # must print nas-main
kubectl -n longhorn-system get volumes.longhorn.io "$HANDLE" \
  -o jsonpath='{.metadata.labels}{"\n"}'              # record existing group labels
```

If target is not `nas-main`, **stop**: do not patch the Volume, do not add Runtime Volume
write RBAC, do not rename the class. The same-name `lab-home-longhorn` switch is a separate
coordinator release after W1's independent NAS restore.

## Manual backup through the normal API

Use the member portal/API `POST /me/home/backups`; do not create Backup CRs by hand. Record
`backup_id`, then observe:

```sh
kubectl -n longhorn-system get snapshots.longhorn.io -l lab.example/backup-id=<backup_id> -o yaml
kubectl -n longhorn-system get backups.longhorn.io  -l lab.example/backup-id=<backup_id> -o yaml
```

Pass requires: Snapshot `status.readyToUse=true` with real `status.creationTime`; Backup
`status.lastSyncedAt`, `status.progress=100`, `status.backupCreatedAt`; target URL contains
`192.168.1.201:/nas/longhorn-backup` and the Home volume name. READY must use that actual
completion time; a queued/running/failed backup must not move `last_success_at`.

Restore to an independent new volume/claim (Longhorn UI/CR fromBackup) and compare a unique
marker/hash; never restore over Home or delete evidence.

## Automatic RecurringJob relation

```sh
kubectl -n longhorn-system get recurringjobs.longhorn.io -l lab.example/owner-id=<A-uuid> -o yaml
kubectl -n longhorn-system get volumes.longhorn.io "$HANDLE" \
  -o jsonpath='{.metadata.labels.recurring-job-group\.longhorn\.io/lab-home}{"\n"}'
```

Longhorn selects volumes by the volume's recurring-job-group label matching the job's
`groups`. A RecurringJob object alone is **not** proof. If the label is absent/not `enabled`,
record "automatic backup not selected on this Volume" and stop claiming automatic success;
do not wait for a fictional schedule and do not rewrite the backup engine.

## Isolation matrix

| Check | Expected |
| --- | --- |
| A workspace 1 and A workspace 2 (different computes) read/write same `/home/<short>` | shared file visible both ways |
| Stop/rebuild A workspace 1 | Home PVC/PV remain; workspace 2 still reads/writes; files persist |
| B GET/PATCH A Home or backups | 403/404; B's list never contains A jobs |
| B mounts/reads A Home via template/PVC | denied by admission/owner binding |
| Workspace direct `/nas` or NFS RPC `192.168.1.201:2049` | not mounted; connection blocked/timeout; temporary `*(rw)` export is no excuse |
| B own Home | writable with B's registered UID/GID; separate capacity 2GiB |
| Labels | owner/workspace/build/reservation not forgeable; no hostPath/privileged |
| Runtime NetworkPolicy | only the exact control API `.205:6443` addition; legacy `.179` retained; no LAN/workspace NAS widening |
