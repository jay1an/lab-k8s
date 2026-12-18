# Independent exchange NAS checklist (operator-run; not executed here)

No step in this checklist is run by W1 or by the candidate generator. Use only disposable test
bindings and temporary directories until the central/W2 integration window.

## Export and identity

- [ ] New export root is dedicated (example `/exports/exchange`), not `/nas`, `/mnt/nas`, or a
      parent of either. Only `/exports/exchange/<storage_id>` is exported; no parent export.
- [ ] Bindings are exact `storage_id` (32 lowercase hex), `coder_uuid`, `nc_uid`, `posix_uid`,
      `enabled`, `generation`; storage/coder/Nextcloud/POSIX identifiers are unique.
- [ ] Ordinary UIDs are distinct (example 64001/64002) and preserved end-to-end; UID 0/99 are
      not used as ordinary identities. `root_squash` is enabled; `no_root_squash` and
      `all_squash` are not used. No UID merge or editable identity map changes existing exports.
- [ ] NAS export client list contains only the approved compute nodes; control/portal/cloud and
      other nodes are denied. Test both compute nodes that must have access and a third node
      that must not.
- [ ] Read-only probes: `exportfs -v`, mount source/options, directory owner/mode, NFSv4 UID
      presentation, root access denied, A reads/writes A but not B, B reads/writes B but not A.
      Record exact commands/output digests; never record private file content.

## Network, quota and writes

- [ ] Workspace Pods cannot connect directly to NAS NFS ports 111/2049 (NetworkPolicy/egress
      evidence or denied probe); only the controlled NFS client path is permitted.
- [ ] Per-storage quota is configured and observed equal to the declared limit; exceeding it
      returns EDQUOT/Disk quota exceeded; no partial/unsafe file is visible.
- [ ] Full-disk simulation returns ENOSPC, leaves no published partial target and keeps the
      original file. Test with a disposable file only.
- [ ] All normal writes use same-directory temporary files plus atomic rename; cross-user
      reads/writes are denied; root is restricted.

## Backup, restore and retention

- [ ] Backup target is separate in failure domain from the live exchange export; a missing
      target or same device/domain is `unverified`, not success. Record mount/source evidence,
      not merely a different directory.
- [ ] Backup and restore use the same binding (`storage_id`, `coder_uuid`, `nc_uid`,
      `posix_uid`, `generation`); wrong-person restore and restore-over-existing-target are
      rejected. Per-file SHA-256 manifest and restored digest match.
- [ ] A single user cannot delete another user's backup; retention and key-reference/encryption
      policy are recorded by the target service. Key material is not printed/stored in this
      repository.
- [ ] Restore a deleted synthetic file/set into a fresh temporary target; verify bytes and
      binding, then remove only temporary test resources. Independent off-site proof remains
      required before launch.

## Candidate and rollback

- [ ] Generate PV/PVC JSON with `cli.py`; keep default `enabled: false` until all evidence is
      verified by `verify.py`; never publish from an unverified checklist.
- [ ] PV is Retain and statically claimRef-bound; storage class is empty; NFS path is the exact
      single `storage_id` child; no existing `/nas` mount or public datasets/models change.
- [ ] Rollback: disable the exchange feature/PV/PVC objects first, stop writes, retain the
      export and backup data, unmount only new exchange mounts; do not delete `/nas`,
      existing personal volumes, public mounts, old archives, backups or user files.
