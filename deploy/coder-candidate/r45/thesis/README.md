# R45 thesis workflow (isolated reference)

`workflow.py` is an executable contract for the thesis permission model. It is
not the production Nextcloud or the archive watcher. It serves actual HTTP web
pages and WebDAV methods on loopback and uses an isolated data/users JSON store.

Roles:
- `/lab-students` or `/lab-teachers`: student submission capability; a student
  sees only `theses/<own-id>/`.
- `/lab-teachers`: list all submissions and POST the archive confirmation.
- `/lab-nextcloud-admins`/`admin`: no implicit teacher, no implicit access.
- `/lab-platform-admins`: no Nextcloud access.

Security:
- `PUT` only into own folder; same-name different content 409 preserves original;
- `DELETE/MOVE/COPY/MKCOL/LOCK`/sharing path 403;
- archive confirmation copies to `archive-receive/<owner>/` with MANIFEST and
  `READY_FOR_WATCHER`; never writes a final immutable archive;
- duplicate confirmation same content is 200 duplicate; differing receive
  content 409; receive failure 503 is retryable;
- authorization is re-read each request, so removing groups revokes old web and
  app-password tokens.

Test: `python3 -m unittest -v test_workflow` (loopback HTTP, two students,
teacher, admin, platform-only, revocation, duplicate/conflict/retry).

Nextcloud mapping: see `groupfolders-plan.json`. One Nextcloud group per
student, one groupfolder per student assigned to that group (write, no delete,
no share) and `/lab-teachers` (read). Do not map Lab platform admins; only users
explicitly holding `/lab-teachers` see all. `r8-admin` requires explicit
`/lab-teachers`, `/lab-nextcloud-admins`, `/lab-library-admins`; `r45-teacher`
only `/lab-teachers`. Keycloak account matching is by issuer+subject, never
username; removing a group must remove the Nextcloud folder/group membership
and old Nextcloud sessions/app passwords must be revoked explicitly.

## Confirmation batches

The first teacher confirmation snapshots the files at that moment in a hidden
`.incoming-*` directory, then atomically renames it to
`archive-receive/<owner>/`. State is `QUEUED_FOR_WATCHER`, not immutable final
archive. A later file/version is a changed submission: confirmation returns 409
and never alters the first batch. Duplicate identical confirmation is
idempotent. A lock serializes concurrent confirmations; a copy failure leaves
only a hidden temp dir and returns 503 for retry.

`nextcloud_thesis.py` performs the same confirmation against a real Nextcloud
groupfolder over WebDAV using the teacher's credentials. It never deletes or
writes the groupfolder/final archive.

## Realtime Nextcloud integration command

```bash
cd deploy/coder-candidate/r45/thesis
QA=/home/jay1an/coder/development/target/review-r45.Q8MXYK2w \
GF_ZIP=/tmp/groupfolders-22.0.7.zip \
bash run-nextcloud-integration.sh
```

It installs an isolated Nextcloud 34.0.6 + groupfolders 22.0.7 in a temp
directory, creates two students, teacher, admin2 and platform-only user,
assigns per-student groups/folders, starts a loopback PHP server and exercises
real WebDAV + teacher archive. groupfolders 22.0.7 was not in the supplied
cache; the zip was fetched from the upstream v22.0.7 tag.
