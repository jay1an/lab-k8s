# Nextcloud public library and automatic publish (W1 R45)

## Architecture

- Public `/datasets` and `/models` are the existing Nextcloud read-only external mounts of
  `192.168.1.201:/nas/datasets` and `/nas/models` (same NFS source as Coder workspaces).
  Set `readonly=true`, `enable_sharing=false`, `filesystem_check_changes=1` on both mounts.
  Students/teachers can read and download; no direct write, delete, move, copy-to-public, rename
  or share-write is possible through these mounts.
- Each allowed student has two writable personal folders:
  `<Nextcloud data>/<uid>/files/Library Uploads/datasets/` and `.../models/`.
  The UI path is **Library Uploads → datasets/models**. Students create a new file there (or in
  a subfolder) with the normal Nextcloud upload/WebDAV; completed uploads are auto-published.
  The upload folder is private; another user cannot read it.
- `publisher.py` scans only those two roots for the listed `submit_users`. It ignores all other
  files/folders (papers, personal files, hidden names, `.part`, symlinks). It copies a complete
  file into a staging directory on the **same NAS filesystem** outside the public mounts, fsyncs
  it, and atomically `link(2)`s it into the library. Existing targets are never overwritten:
  `EEXIST` is a conflict, leaving both the old public bytes and the submitted source intact.
  The source is retained and recorded; no public temporary/partial file is created.
- A successful publish is visible after the configured refresh/`filesystem_check_changes`;
  `filesystem_check_changes=1` is the primary mechanism and optional `refresh_command` performs
  a fixed scoped/OCC scan. No user-controlled command or path is executed.
- Papers are never in the public roots. The existing teacher/research archive service is
  untouched; this publisher does not trigger final archive and does not accept `papers/`.

## Deployment candidate

Run as root only in the approved window; use a dedicated service account with read access to the
Nextcloud data upload subtree and write access to the publisher NAS mount:

```sh
# 1. Inspect existing public mounts and their IDs; do not create a second writable mount.
sudo -u www-data php /var/www/nextcloud/occ files_external:list --output=json
# IDs are examples: preserve existing IDs/source values.
sudo -u www-data php /var/www/nextcloud/occ files_external:option <datasets-id> readonly true
sudo -u www-data php /var/www/nextcloud/occ files_external:option <datasets-id> enable_sharing false
sudo -u www-data php /var/www/nextcloud/occ files_external:option <datasets-id> filesystem_check_changes 1
sudo -u www-data php /var/www/nextcloud/occ files_external:option <models-id> readonly true
sudo -u www-data php /var/www/nextcloud/occ files_external:option <models-id> enable_sharing false
sudo -u www-data php /var/www/nextcloud/occ files_external:option <models-id> filesystem_check_changes 1
```

Create the upload folders for actual student UIDs from the provider group (the group GID is
resolved from `user_oidc`; do not hardcode display names):

```sh
data=$(sudo -u www-data php /var/www/nextcloud/occ config:system:get datadirectory)
for uid in <actual-student-uids>; do
  sudo -u www-data mkdir -p "$data/$uid/files/Library Uploads/datasets" \
    "$data/$uid/files/Library Uploads/models"
  sudo -u www-data php /var/www/nextcloud/occ files:scan "$uid"
done
```

List the actual configured UIDs into `submit_users` in `publisher.json` (never include the
emergency local admin or accounts outside the approved student group). Create the publisher
NAS mount at `/srv/lab-library/nas` (the NAS **root** is not mounted into Nextcloud; only
`datasets/` and `models/` are exposed), with a private `.lab-library-staging` directory on the
same filesystem, and state at `/var/lib/lab-library`. Install `lab-library-publisher.service`
and the sample config via the normal root deployment mechanism. Verify:
`staging_root` and `nas_root` share a filesystem; service can read upload files and write only
the staging/library paths; public mounts remain read-only.

The publisher does not use a writable external mount as the public library. It retains source
files; conflict sources remain; source cleanup/archival policy is a separate approved operation.

## Rollback

1. Disable/stop `lab-library-publisher.service` first (no further publications).
2. Keep all public library files and both source upload folders; do not delete conflict sources.
3. If the mount options were changed, restore the previous `readonly`, sharing, and
   `filesystem_check_changes` values from the pre-change inventory; remove only the new upload
   folders if approved (retain user files until separately reviewed).
4. Leave Coder workspace mounts, NAS archives, publisher staging and existing public mounts
   intact unless a separate approved recovery says otherwise. No rollback step deletes files.

## Tests

```sh
cd deploy/platform/nextcloud/library
python3 -m unittest test_publisher -v
```

Unit coverage: nested publish, already-published skip, conflict preserving old+source, concurrent
same-name (one link wins, one conflict), hidden/.part/symlink/papers ignored, stable-file
settling, transient error retry, refresh hook. Isolated Nextcloud/WebDAV evidence is in
`../evidence-r45-library.json`.


## Observed isolated Nextcloud/WebDAV evidence

Temporary Nextcloud 34.0.6.2/SQLite/PHP8.3/loopback instance (no NAS, no real users):

- Student 1 and student 2 each had private `Library Uploads/{datasets,models}` folders; public
  `/datasets` and `/models` were local read-only external mounts (`readonly=true`,
  `enable_sharing=false`, `filesystem_check_changes=1`).
- WebDAV: student public reads 200 (including other student), public existing PUT/DELETE/MOVE/COPY
  all 403, MOVE from upload folder into public 403, other student's upload folder 404.
- New upload (201), nested path and 5 MiB file published; public reads 200 and bytes matched.
- A second student's same-name upload was rejected as a conflict: public old bytes and both
  sources stayed unchanged. `.part`, hidden/symlink and `papers/` files were ignored.
- After publish, `filesystem_check_changes=1` made the new file visible on the next request
  without a manual scan; scoped/manual `occ files:scan --all` also showed it.
- All temporary users, DB, folders, server and state were removed after capturing evidence:
  `evidence-r45-library.json`.

The test used local groups/UIDs; production must use the actual `lab-students` UID list and
provider-derived group IDs. It did not verify Coder workspace mount visibility or NAS `link(2)`
semantics; those are field checks.

## R45 cloud-02: persistent refresh, complete upload and trusted group membership

- **Refresh is durable.** When a file is published and a `refresh_command` is configured, the
  target is written to the state file as `pending_refresh` before the command runs. A failed or
  timed-out refresh is retried by the next publisher process/restart, even when no new file was
  published; once the command returns 0 all pending entries are cleared and no idle command is
  run. `filesystem_check_changes=1` remains the primary zero-command visibility mechanism.
- **Upload completeness is verified, not inferred from age.** Source identity (size, mtime,
  ctime, inode) is captured before reading; after the copy it is compared again before the atomic
  link. If the source changed during the copy, the temporary file is removed and nothing is
  published (it is retried later). `.part`/hidden input is ignored. `settle_seconds` is only an
  additional quiet-period guard, not the completeness test.
- **Readable published bytes.** The private same-volume staging copy is fsynced/mode 0644 before
  the link; new directories are 0755. Source files are not changed. NAS ACL/UID prerequisites:
  Nextcloud and the Coder workspace reader identities must be allowed to read the approved
  `datasets`/`models` trees; only those two trees (and the private staging area for the publisher)
  need that access. Do not relax ACLs on `/nas` or backup/archive data.
- **Trusted group membership.** Prefer a command from the trusted Nextcloud group, not a static
  user list:

```json
{
  "submit_members_command": ["/usr/bin/php", "/var/www/nextcloud/occ", "group:list", "--output=json"],
  "submit_group": "<actual-lab-students-group-id>"
}
```

  `submit_group` is the actual provider/Nextcloud group ID resolved on the field, not a display
  name. The command is run each cycle; a failed/empty/missing group result fails closed (no
  publication). Removing a user from the group stops scanning that user's upload folder on the
  next cycle; pending refresh work remains independently retryable. `submit_users` is only a
  compatibility fallback for local tests, not the production source.

### One-command isolated Nextcloud/WebDAV verification

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -B deploy/platform/nextcloud/library/integration_test.py \
  --output deploy/platform/nextcloud/library/evidence-r45-library-02.json
```

It creates only an isolated temp Nextcloud from the central 34.0.6 cache, uses loopback HTTP and
temporary SQLite/users, and removes everything afterward. It exercises actual `/remote.php/dav/
files/`: public reads, cross-user visibility, public existing PUT/DELETE/MOVE/COPY refusal, share
creation refusal, new upload, conflict preservation, interrupted chunked upload vs completed
chunked upload, 100 MiB upload, publisher refresh failure/restart recovery, and group revocation.
`filesystem_check_changes` is set to 0 in this test so the refresh path is exercised; production
may use 1. Coder workspace physical read-only mounts remain a separate field check; the test
verifies the public data path/permissions, not the Coder/NAS physical mount.
