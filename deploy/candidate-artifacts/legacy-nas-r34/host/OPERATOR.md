# R34M legacy host operator package

Default is plan-only. Real actions require root on the named host and `--execute`.

## A. Observer registry mapping (control only)

1. Discover the old NFS observer registry path from the unit, never guess:
   `systemctl show -p LoadCredential --value lab-storage-observer-nfs.service`
   (expect `registry:/path/...`).
2. Dry run:
   `sudo host_retire.py observe-map --host lab-control-01 \
      --registry-longhorn /etc/lab-storage-observer/registry-longhorn.json \
      --registry-nfs <path-from-unit>`
3. Check plan: only admin `913005cc-de2e-4ecc-a987-8dd770bcaf98` removed from NFS; Longhorn
   binding `namespace=coder-u-<full uuid>`, `claim=home-<uuid32>`, `volume=<PV>`; other users
   untouched; mode/owner preserved.
4. After review, append `--execute` to atomically replace both registries and restart
   the Longhorn and NFS observer services.

## B. Archive old default backup (control only)

The archive reads `/data/lab-longhorn-backup`. On execution the tool mounts the NAS export
temporarily and writes to the empty `platform-backup/legacy-control-r34/` directory.

```sh
sudo host_retire.py archive --source /data/lab-longhorn-backup \
  --target /mnt/nas-platform-backup/legacy-control-r34            # plan
sudo host_retire.py ... --execute                                  # copy + readback
```

- Copy preserves mode/owner/mtime and symlinks; rejects symlink escape, source reassignment,
  and any non-empty target. Every small file is compared byte-for-byte; metadata saved as
  `SOURCE-METADATA.json`. NAS target 99:99 is acceptable; no chown. Source is kept.
- If unmount fails, the tool returns an error and retains the temporary mountpoint.

## C. Final retire gate (NOT ready today)

`host_retire.py retire --evidence <json>` requires all true:
`legacy_members_retired, reservations_released, no_legacy_nfs_pvc_pv, no_legacy_consumers,
no_default_backup_dependency, admin_ready_longhorn, nas_backup_verified,
archive_readback_verified`, plus `delete_whitelist` and `stop_units`.

Control units allowed: `lab-nas-legacy-address.service`, `lab-storage-executor.service`,
`lab-storage-runner.service`, `lab-storage-observer-nfs.service`.
Compute retirement runs on `lab-t4-01` or `lab-t4-02` and may only stop
`lab-nas-legacy-route.service`. Its input must omit export and directory deletion requests.
Forbidden: internal tunnel, Longhorn observer,
any other `lab-storage-*`; no global NFS/iSCSI/multipath changes.
Deletion only paths under `/data/lab-storage-platform/users/<admin>` (or legacy admin path)
explicitly whitelisted; never whole `/data` or `/data/lab-storage-platform`; r22a/r22b/NAS
data protected. Missing evidence or unknown service/path refuses.
