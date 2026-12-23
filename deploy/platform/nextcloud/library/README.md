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

## R45 cloud-03: result visibility, mount/upload provisioning and final test gates

- Conflict/published outcomes are written only to the submitter's private Nextcloud folder
  `Library Uploads/results/<library>/<relative>.json`. The payload contains only `library`,
  the submitter's relative path, `status` and a generic message; it contains no NAS path, no
  other user's identity and no file contents. The result path is outside the two publication
  roots and is never published. A refresh/scan makes it visible in the uploader's UI.
- Authorization failure or an empty/missing group stops **new** publication but does not skip a
  previously queued refresh: pending refresh is still retried, and after success no idle refresh
  runs. A long-lived publisher reloads state after acquiring the process lock, so a second
  pre-built instance cannot overwrite a pending refresh with stale state.
- `provision.py` is the default-preview mount/upload-folder candidate. It validates that the
  public sources are exactly `<nas_mount>/datasets` and `<nas_mount>/models` (never the NAS root)
  and uses the trusted group command for UIDs. `--apply` requires root and only creates/configures
  the two public mounts, creates only the per-user `Library Uploads/{datasets,models}` folders
  (owner matched to the user's `files` directory), and saves rollback state. `--rollback` removes
  created mounts and only empty created folders; it never deletes user files. It does not create
  a writable public mount. Preview is the default; see `provision.example.json`.
- Real field requirements: caller supplies the actual `lab-students` group ID, NAS root/mount
  paths, Nextcloud `occ`/PHP invocation and data root. Public mount options are read-only/no
  sharing/change checking; the publisher service still needs the NAS write ACL only on staging
  and the two approved library trees. No step relaxes the whole NAS or alters old mounts/archive.

## R45 cloud-04: provisioning plan/apply consistency and real rollback

- `provision.py` now uses one planned directory list for preview and apply: `Library Uploads`,
  `Library Uploads/datasets`, `Library Uploads/models` per actual student. Existing directories
  and files are left untouched; a path that is not a directory is refused.
- Existing mounts are accepted only when their source matches exactly and their applicable
  group is exactly the approved group (no other users/groups). Source or user-scope mismatch
  stops the operation before any write.
- Read-only is set and read back via `files_external:list` before sharing/change options and
  before the approval group is granted. New mounts are created ungrouped, set read-only, read
  back, then granted the approved group; a failure cannot expose a writable library to students.
- Every create/ID lookup/option/group/scan/delete/rollback command return code is checked.
  State is written atomically before mutations, preserves the original rollback record across
  repeated or interrupted applies, and records created mounts/options/dirs. `--rollback` restores
  recorded options, deletes only tool-created mounts and removes only empty created directories.
- `provision.example.json` remains preview by default; `--apply` requires root. Use the real
  `lab-students` group ID, NAS mount (`/mnt/nas` in the example) and Nextcloud OCC path.
- Isolated 34.0.6 evidence: `provision_integration_test.py` sets the temporary public mounts to
  writable/sharing/check=0, applies provisioning (actual OCC options become readonly/no sharing/
  change-check=1, public write 403), then rolls back and confirms the original options return.
  No sudo; patches only the root-operation guard and `chown` for the temp user. Evidence:
  `evidence-r45-provision-04.json`.

## R45 cloud-05: first-mount scope, interruption and verified rollback

- A new public mount is created with `--applicable-group=<temporary empty group>` (unique
  `lab-library-provision-*`). There is never an all-users mount. The temporary group is verified
  empty, the mount is read back for the temporary group/source, read-only/no-sharing/change-check
  are set and read back, then the approved group is added and read back. Only after the approved
  group is confirmed present is the temporary group removed from the mount and deleted. If
  interruption occurs before the approved group is added, both member and non-member requests
  see no library; retry resumes idempotently from state.
- State records created mount ID/source/library/temp group before/during creation. Apply can
  resume an interrupted creation; a retry never creates a second mount for the same library.
- Rollback validates every recorded created mount first: recorded ID must exist, name/source
  must match, and a same-name different-ID object/unrecorded ID/source change aborts without
  deleting anything. Only verified tool-created mounts are deleted with OCC's `--yes`; the mount
  list is read back. Repeated rollback is idempotent, preserves user files and does not delete
  replacement mounts. Changed options are restored only when the recorded object still matches.
- Tests: `cloud-provision.py` 2 OK, `test_provision.py` 6 OK (adds replacement/source/unrecorded
  ID rollback refusal and double rollback), `cloud-first-mount.py`:
  `Interrupted GET member/nonmember [404, 404]`, after retry `[200, 404]`, rollback true.
  Evidence: `evidence-r45-first-mount-05.txt`; actual provision options/rollback:
  `evidence-r45-provision-04.json`.

## R45 cloud-09: Nextcloud app direct upload and staged publisher

### App

`app/` is a standalone Nextcloud app `lab_library` (navigation: 公共数据集 / 公共模型):

- Fixed routes `GET /apps/lab_library/datasets` and `GET /apps/lab_library/models` (Nextcloud
  rewrite mode; with no rewrite use `/index.php/apps/...`). Navigation entries are in
  `appinfo/info.xml`; a Files-app observer adds an "上传资料" link when browsing
  `/datasets` or `/models` in Files, without changing Files read-only behavior.
- Pages use the real Nextcloud login session; API requires the session CSRF token
  (`requesttoken`). Server group checks use the configured student group
  (default `sha256("1_0_/lab-students")` for provider 1) or `lab-library-admins`. Ordinary
  teachers do not pass the check; local emergency admin is not automatically granted.
- `POST /api/init`, `POST /api/chunk`, `POST /api/complete`, `GET /api/status`,
  `POST /api/retry` implement chunked upload. The client never supplies UID or absolute path;
  the library name is limited to `datasets|models` and relative paths are validated server-side.
  Chunks and assembled source live under the configured private `staging_root` outside every
  user's file tree. The web process never writes the public NAS library.
- Success status, conflict status/message and retry are shown in the page; no server path or
  other user's information is returned. Files and WebDAV browsing remain read-only.
- Install/configure (root coordinator; no field change by worker):

```sh
cp -a app /var/www/nextcloud/apps/lab_library
sudo -u www-data php /var/www/nextcloud/occ app:enable lab_library
sudo -u www-data php /var/www/nextcloud/occ config:app:set lab_library staging_root --value=/var/lib/lab-library-upload
sudo -u www-data php /var/www/nextcloud/occ config:app:set lab_library student_group --value=<actual provider student group ID>
sudo -u www-data php /var/www/nextcloud/occ config:app:set lab_library admin_group --value=lab-library-admins
```

  `staging_root` must be private to the Nextcloud web identity (UID 99 in the current
  deployment), outside `nextcloud-data/<uid>/files`, and readable by the publisher service.
  The publisher needs no public NAS write through the web process; it reads staging and uses
  its existing same-volume NAS staging and atomic link.

### Publisher job protocol

Add `staged_jobs_root` and `staged_files_root` (and optional `job_ttl_hours`) to the publisher
config, for example `app/publisher.app.example.json`. The app writes a job JSON under
`<staging>/jobs/<job-id>.json`, chunks under `<staging>/chunks/<id>/`, and the assembled upload
under `<staging>/files/<id>`. Publisher processes only jobs whose status is `ready`, only for
currently authorized group members. It revalidates the relative path, source size/SHA-256,
publishes through the existing private same-volume staging + atomic link, reads back the target
digest, and only then deletes the app staging source/chunks. Success/failure/conflict state is
written back to the job JSON and read by the app status endpoint. Conflict retains the source
and job for retry; failed/conflict jobs are not auto-deleted. Job JSON is server-side only;
the app returns only status/message/received counts.

Refresh visibility uses the existing `filesystem_check_changes`/refresh path; the app result is
not placed in the browser-visible public library. App incomplete uploads older than
`upload_ttl_seconds` (default 86400) are removed by the app on the next init for that user;
publisher removes stale `uploading` staging jobs older than `job_ttl_hours` (default 24).
Only system staging/chunks/jobs are removed, never a user's original files.

### Old Library Uploads transition

- New app uploads do not create or require old `Library Uploads` folders. Keep the existing
  scheduled publisher and old upload folders during the transition; do not hide a directory that
  is still publishing.
- Before stopping the old entry: inventory old folders/results, drain pending jobs, stop the
  old timer/publisher, confirm no non-empty old directories, then retire only with approval.
  Never automatically delete non-empty `Library Uploads`, results, conflict sources, or user
  files. Rollback re-enables the old publisher/config and retains both old and app staging; no
  automatic deletion of published public files.
- The app's navigation/Files links remain reachable only while the app is enabled; disabling the
  app and restoring the previous config is the rollback for the UI.

### App integration command

```sh
cd deploy/platform/nextcloud/library
python3 -B app_integration_test.py
python3 -B -m unittest test_publisher test_provision
```

`app_integration_test.py` uses the central 34.0.6 prep cache and a temporary SQLite/HTTP
instance. It tests real app HTTP routes/API with login sessions and CSRF: student upload,
publisher job handoff, target digest/cleanup, cross-user read, conflict/retry, teacher/revoked
403, models path, interrupted chunks, 100 MiB (20 chunks), stale upload cleanup and public PUT
403. A graphical browser binary (chromium/firefox) is not installed in this worker environment;
the browser UI/JS click-through and real browser login session remain a field/QA check, not
claimed as tested.

## R45 cloud-10: browser CSRF headers, Files path tracking and retry feedback

- `app/js/library.js` uses `document.head.dataset.requesttoken || OC.requestToken` as the
  session token. It is sent only in the `requesttoken` header (never URL/log/cross-origin) and
  the same-origin DAV PROPFIND also sends `X-Requested-With: XMLHttpRequest`; status GET and
  all POSTs carry the token. CSRF checks and read-only authorization remain enabled.
- The page reads an optional `?path=...` (safe relative components) from the library link, so a
  Files subdirectory link opens the app at the same current directory. Downloads use the
  authenticated same-origin DAV URL with `?download=1` and `download` attribute; the browser
  session performs the authentication (no token in the URL).
- `app/js/files.js` recomputes the current `/apps/files` directory on history/popstate/hash/URL
  changes and periodically: datasets/models links update target and subpath; leaving those
  mounts or opening a private folder removes the link. It never changes Files read-only
  permissions.
- Conflict/failed results attach a retry button that polls `/api/status` after `/api/retry`,
  updates the displayed status and keeps a new retry button when still conflicting; it does not
  merely say "requested".
- Isolated Chromium evidence (central `/tmp/chromium` + Playwright):
  - central `cloud-library-browser.py`: PROPFIND 207, init/chunk/complete/status 200, published
    `browser.txt` visible and bytes `browser`.
  - `browser_extra_test.py`: Files `datasets/sub` link `/index.php/apps/lab_library/datasets?path=sub`;
    switching to `models` changes link to `/index.php/apps/lab_library/models`; private folder
    link count 0; authenticated download event 14 bytes and bytes match; conflict retry result
    remains `同名冲突...` with one retry button after click.
  - `browser_conflict_test.py`: before/after retry both show conflict status and button remains.
  Evidence: `evidence-r45-browser-10.txt`.
- Test commands:

```sh
cd deploy/platform/nextcloud/library
NO_PROXY=127.0.0.1 python3 -B browser_extra_test.py
NO_PROXY=127.0.0.1 python3 -B browser_conflict_test.py
NO_PROXY=127.0.0.1 python3 -IB /home/jay1an/coder/development/scripts/review/r45/cloud-library-browser.py
```

The browser scripts use only temporary instances and do not change old timers, field data or
production configuration. The `browser_extra_test.py` download click uses a DOM click on the
authenticated download anchor because Playwright's locator click waits on the Nextcloud download
navigation; the observed browser download event and byte comparison are real.

## R59 public library

Use `app/js/r59/library.js` and `app/css/r59/library.css` with the matching template.
The release keeps the two previous static paths for older cached templates.
The Files action follows folder changes without polling. The download link points
to the regular authenticated DAV resource and uses the browser download attribute.

The picker captures the current directory and any explicit subdirectory once.
Selecting a folder shows a file list, size and exclusions before submission. Hidden
paths, empty files and partial upload names are excluded. Each file is finalised
individually. A complete batch is not atomic. Only the publisher can place bytes
in the shared read-only mounts. An interrupted file can be resumed in the open
tab. Reloading the tab restores publication checks for completed transfers using
the owner's job IDs. An incomplete byte transfer needs a fresh file selection
after reload. A conflict can be retried under a new name with the same staged
source, same user, path, library and digest. No public file is renamed.

The isolated checks are `app_integration_test.py` and
`scripts/review/r59/library.py` from the repository root. Both use an ephemeral
Nextcloud, test accounts and a separate storage tree. They do not require access
to the production NAS.
