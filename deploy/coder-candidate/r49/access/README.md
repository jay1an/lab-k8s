# R49 exchange access prototype (offline)

This directory is an offline, default-off candidate for the per-account
`/exchange` access layer. It does not mount NFS, call Nextcloud, change a
template, connect to a cluster/NAS or contain real credentials. It is intended
to make the binding, path, upload and revocation rules executable before W1/W2
provide the real export and Nextcloud contract.

## Shared synthetic binding

Each server-side binding has exactly:

```json
{
  "storage_id": "<32 lowercase hex characters>",
  "coder_uuid": "<canonical UUID>",
  "nc_uid": "synthetic-nc-account",
  "posix_uid": 31011,
  "enabled": true,
  "generation": 1
}
```

`storage_id` is random 32-character lowercase hex (not a display name).
`BindingRegistry` rejects duplicates and mutated identities, rejects root or
service POSIX IDs including 99, and requires a new generation for disabling or
replacing a binding. A session carries the granted generation; every operation
re-reads the current binding, so disabling/revoking immediately rejects old
workspace and Nextcloud sessions.

## Offline components

- `access/store.py`: per-storage private directory, strict relative paths,
  no symlinks/special files, short-write-safe chunk writes with declared-length
  and optional SHA-256 validation, re-authorization during upload, hidden
  `.upload-*.part` staging, atomic hard-link publish/rename without overwrite,
  same-name conflict protection, rename/delete/refresh. POSIX UID validation is
  restricted to 1000..2147483646.
- `access/workspace.py`: default-disabled `/exchange` PVC mount plan. The claim
  is deterministic `exchange-<storage_id>`; only the owner's pre-bound claim is
  accepted, mounting is only at `/exchange`, and no `emptyDir` path exists. A
  disabled or invalid binding refuses the plan. When `isolated_available` is
  false, it returns an explicit import/export mode with no mount.
- `access/nextcloud.py`: per-user Nextcloud external-storage `webdav` plan and
  adapter. The plan contains a `credential_ref`, never a password; sharing is
  disabled, the mount is writable, and the server identity/session is checked
  on every operation. The adapter never exposes server credentials.
- `access/workspace.py` `ExplicitTransfer`: export/import require an explicit
  selected-file list (no implicit "copy everything"), are confined under the
  authorised local root, and reject symlink parents/dangling links, incomplete
  hidden files and traversal paths.

The offline store enforces user ownership by binding and storage root. Actual
POSIX UID enforcement, NAS export options, root squash and workspace access to
the storage service must be proven by W1's isolated NAS evidence; the Python
process cannot prove a kernel UID boundary. Do not substitute this prototype
for a real mount.

## Default and opt-in

`DEFAULT_EXCHANGE_ENABLED` is false. `workspace_plan(...)` and
`external_storage_plan(...)` return a disabled plan with no mount/credentials
unless the caller explicitly passes `enabled=True`. `NextcloudAdapter` has the
same `enabled` default. No production template or Nextcloud configuration is
changed by this directory.

## Tests

From the candidate directory:

```sh
cd deploy/coder-candidate/r49/access
python3 -IB -m unittest discover -s tests -v
```

The tests use random synthetic storage IDs, synthetic UUIDs/passwords, temp
directories and no external network. They cover two users' bidirectional
workspace/Nextcloud read-write, rename/delete/refresh, same-name conflict,
disconnect with hidden partial files, symlink/path traversal refusal,
owner/claim/mount guards, default-off/fallback plans, disabled old sessions,
Nextcloud share refusal/credential separation, batch explicit transfer and the
shared contract validation.

## Integration boundary

W1 must provide the isolated NAS export and real POSIX UID/root/path evidence;
W2 must provide the Nextcloud external-storage/WebDAV contract and real
lifecycle/revocation endpoint. Until both are reviewed and the joint test is
run, the only safe fallback is `ExplicitTransfer` / explicit import-export, not
a workspace `/exchange` mount or a writable WebDAV mapping. First trial should
use two synthetic owners and a temporary NAS root; no production NAS, cluster,
credentials or user files are touched here.

## Nextcloud adapter gate (third round)

`NextcloudAdapter` defaults to disabled. While disabled, `session()` and
`refresh()` reject rather than returning a usable session. Sessions obtained
while enabled carry the adapter epoch; disabling the adapter permanently
revokes those old sessions, even if it is re-enabled (a fresh session is
required). Direct workspace sessions remain independently authorized.

The external-storage root is always exactly `/<binding.storage_id>`. A caller
cannot supply `/`, another user's root, multi-level, percent-encoded, uppercase,
dot-segment or trailing-slash variants; any supplied root is compared literally
with the bound storage root.
