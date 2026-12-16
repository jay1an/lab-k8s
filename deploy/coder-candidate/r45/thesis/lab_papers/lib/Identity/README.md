# R46 Identity\Directory (W3)

`OCA\LabPapers\Identity\Directory` is the server-side identity and
student/advisor relation service. W2 resolves the session (`IUserSession`) and
injects this class with Nextcloud DI:

```php
$directory = \OCP\Server::get(\OCA\LabPapers\Identity\Directory::class);
```

It never accepts a name or a UID from a request body. Names come from the
Nextcloud account synchronized by `user_oidc`; groups come from the trusted
Nextcloud group backend. W2 must take the operator UID from the session, check
the object/revision and pass only the stable Nextcloud UID to `canReview`.

## Contract methods

- `profile(string $uid): array` — `uid`, `name`, `login`, `named`, `student`,
  `teacher`, `admin`, `active`. Missing/disabled/projection failures return an
  inactive profile. The class does not return an uploaded/request name.
- `advisors(string $studentUid): array` — reduced `{uid,name,login}` for active
  current advisors. Callable by the student, archive admin, or an assigned
  active teacher; unrelated accounts get `[]`. Disabled/removed teachers are
  filtered even if a stale relation row exists.
- `canAssignAdvisor(string $adminUid, string $studentUid, string $advisorUid): bool`
  and alias `canReassign(...)` — server-side reassignment guard: the target must
  be an active trusted teacher **currently bound** to that student. An admin who
  wants a new candidate must first `assign` the candidate, then reassign the
  paper; this prevents an arbitrary/unbound UID from becoming a reviewer.
- `canReview(string $actorUid, string $ownerUid, string $advisorUid): bool` —
  rejects self-review, missing/disabled accounts, removed teacher group or
  removed relation, actor/advisor argument mismatch and query failures. The
  configured archive admin is independently allowed; an ordinary teacher must
  be current, assigned and active.
- `assign(string $adminUid, string $studentUid, array $advisorUids, string $reason): void`
  — replaces the student's full advisor set atomically with audit. Multiple
  advisors are allowed; duplicate/inactive/missing/self advisors and missing
  student/teacher group are rejected before any write.
- `revoke(string $adminUid, string $studentUid, string $advisorUid, string $reason): void`
  — removes one advisor atomically; idempotent when already absent.
- `people(string $adminUid, int $limit=50, string $cursor='', string $query='', ?bool $named=null)`
  — legacy admin-only paginated shape `{items:[{profile,advisors}], total,
  nextCursor}`; retained for W2 compatibility. `$named=false` finds accounts
  with missing/untrusted names.
- `directoryPage(string $adminUid, int $limit=50, string $cursor='', string $query='')`
  — W2/W4 directory shape `{items,total,nextCursor}` where every item is the
  flat profile fields plus `advisors:[{uid,name,login}]` (no nested profile).
  Includes unbound students and teacher choices; paginated query/filter.
- `bindings(string $adminUid, ?string $studentUid=null, int $limit=50, string $cursor='')`
  — admin-only paginated existing relations with pinned current identity
  snapshots.
- `audit(string $adminUid, int $limit=50, string $cursor='')` — admin-only,
  newest-first immutable audit records with actor/time/reason and
  before/after identity snapshots.
- `previewImport(string $adminUid, array $rows): array` /
  `import(string $adminUid, array $rows, string $reason): array` — batch rows
  `['student'=>uid,'advisors'=>[uid,...]]`; every row is validated first, one
  atomic state write occurs, and any failure writes nothing.
- `IdentityException::$errorCode` is a stable, non-sensitive code for W2 HTTP
  mapping (`admin_required`, `actor_mismatch`, `reason_required`,
  `student_unavailable`, `duplicate_advisor`, `duplicate_import_student`,
  `advisor_not_teacher`, `invalid_cursor`, etc.). Messages never include raw
  external/backend errors.

All admin operations validate the configured trusted admin group and, when a
session user is present, require `$adminUid` to equal that session user. A
non-admin/actor mismatch is denied before reading or writing state.

## Archive admin authorization

There is **no default archive-admin group**. `isAdmin` and every admin method
return false/deny unless the app value `lab_papers.admin_group` is explicitly
set to a trusted archive group. `lab-library-admins` is the public-library role
and is not sufficient; teacher-only and platform-admin-only accounts are also
not sufficient. Do not hardcode a username. A deployment should create a
dedicated group (for example `lab-papers-admins`) and add the intended archive
administrator (for example r8-admin) there explicitly; if the trusted group is a
provider-derived path, configure the hashed group ID. Removing the membership
is read on every request, so existing sessions lose archive management on the
next call. The group decision is independent of `IGroupManager::isAdmin` and of
the platform admin role.

## Login vs OIDC-mapped UID

Nextcloud exposes one account key through `IUser::getUID()`. `user_oidc` keys
the account by immutable provider+`sub` and maps that identity to this UID; a
mutable Keycloak `preferred_username` is not the identity key. The class returns
`uid` and `login` from that server-side UID because Nextcloud 34 exposes no
separate trusted login-name API; do not hash, rewrite or infer a student number
from either. A real name must come only from the synchronized display name, and
a UID/login/hash must never be used as a substitute name. If a future provider
exposes a distinct login name, resolve it from the trusted OIDC claim in the
Nextcloud adapter, not from browser input.

## Names, Keycloak and OIDC sync

Recommended Keycloak user-profile source:

- `lastName` = family name / 姓; `firstName` = given name / 名. Do not derive a
  person's legal name from `preferred_username`, email or the Nextcloud UID.
- For Chinese accounts the full-name order is **family name first**, e.g.
  `lastName + firstName` (usually without a separator). For other locales keep
  an explicit `nameOrder`/`name` claim instead of guessing from characters.
  Configure a Keycloak/OIDC mapper so the `name`/display-name claim delivered
  to Nextcloud is already complete and in the intended order.
- `user_oidc` synchronizes that claim into Nextcloud's display name on login;
  the login/UID remains unchanged (issuer+subject mapping is the stable
  identity). Do not allow a browser form to post a replacement name.

`named` is true only when the server-side display name is non-empty, is not a
login fallback, and the account cannot self-change its display name
(`IUser::canChangeDisplayName() === false`). Disable
`allow_user_to_change_display_name` for these OIDC accounts and do not grant
local display-name edit permission. If the name is missing, editable or the
account projection fails, `named=false`; drafts may continue but formal
submission must stop and the admin UI must show a pending-name record. The
returned `name` is a display value, not proof of identity; use `named` plus
`uid`/`login` for disambiguation because names are not unique.

New-student bulk onboarding: create/import the Keycloak users and groups with
structured `firstName`/`lastName` and the generated callback settings; let
`user_oidc` provision the stable Nextcloud UID and synchronize the name on
first login; then import advisor rows with `import()`. `previewImport()` must
be run before the batch. Accounts must exist in Nextcloud and be in the
configured student/teacher groups; inactive, missing, duplicate or self
relations abort the whole batch.

## Storage and audit

State is persisted in the route-free private directory
`<datadirectory>/lab_papers_identity/state.json` (directory `0700`, file
`0600`), outside `lab_papers` papers and public/personal file mounts. A lock
file serializes mutations; writes use a temporary file plus rename. Corrupt,
unreadable or symlinked state fails closed with `identity_storage_unavailable`
or `identity_storage_invalid`; it is never silently replaced.

Bindings store stable UIDs and audit snapshots store `{uid,name,login,named}`
at the time of the change. Existing audit records are append-only and are not
rewritten when a display name changes or is synchronized later. The store also
records the Nextcloud first-login epoch: if an account with a reused UID/login
is recreated with a different epoch, old relations are not inherited (a zero
epoch is unknown and is treated conservatively).

No database migration is needed for this implementation. If W2 later moves the
store into PostgreSQL, it should implement the same methods behind the injected
`Directory` type; the migration class belongs to W2's migration directory and
must not overwrite the file state while both paths are active.

## PHP example

See `tests/r46_identity/call-example.php`; representative use:

```php
$uid = $session->getUser()?->getUID();
$me = $directory->profile($uid ?? '');
$advisors = $directory->advisors($uid ?? '');
$ok = $directory->canReview($session->getUser()?->getUID() ?? '', $ownerUid, $paperAdvisorUid);
if ($directory->profile($actorUid)['admin']) {
    $people = $directory->people($actorUid, 50, '', $query);
    $directory->assign($actorUid, $studentUid, $advisorUids, 'approved advisor change');
    $history = $directory->audit($actorUid, 50);
}
```
