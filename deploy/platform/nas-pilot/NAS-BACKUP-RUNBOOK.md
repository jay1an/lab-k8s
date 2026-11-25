# NAS backup round-trip runbook (operator; not executed by W1)

Preconditions: BackupTarget `nas-main` created with the URL in HANDOFF-R22.json and
`available=true`; test StorageClass applied; compute `/data/longhorn` healthy. Do **not**
touch rwx-test/rwx-restored, existing Home PVC/PV or old backups.

1. Create a fresh 1Gi RWX test claim:
   `kubectl apply -f pvc-nas-test.yaml` (namespace `coder-u-<test-uuid>`, claim
   `nas-test-home-<uuid32>`, storageClass `lab-home-longhorn-nas-test`).
   Wait `Bound`; confirm the Volume CR `.spec.backupTargetName == nas-main`.
2. Attach a test pod using the CPU init image; write a small non-zero marker:
   `printf 'r22-%s\n' "$(date -u +%s)" > /data/marker.txt; sync`
   record `sha256sum` and mtime.
3. Take a Longhorn snapshot (`Snapshot` CR: `spec.volume=<volume-name>`, `spec.createSnapshot=true`,
   labels `r22-test=true`), wait `status.readyToUse`.
4. Create a Backup for that snapshot:
   `Backup` CR `spec.snapshotName=<snapshot-name>`, `spec.backupMode=full`,
   labels `r22-test=true`; wait `status.backupCreatedAt` and `progress=100`.
   The backup URL must contain `nfs://192.168.1.201:/nas/longhorn-backup` and the test volume
   name; a target that is merely `available` is not a completed backup.
5. Modify the original marker in place and `sync` (this must not be the backup copy).
6. Restore to an **independent** volume using the UI/CR restore-from-backup path
   (`fromBackup=<backup-url>`); mount it read-only in a second test pod and compare the marker
   sha256/mtime to step 2. Do not overwrite the original test volume.
7. Record Backup CR name, URL, target name, completion time, snapshot time, restore volume and
   comparison result in the joint acceptance sheet. Delete only the new test pod/claims when
   approved; keep the backup until review.

Failure handling: any missing target/Completed status, URL pointing at the old default target,
or marker mismatch means the test is failed. Keep both volumes and the backup, do not retry by
overwriting/deleting evidence.
