# lab_exchange_dav

Minimal, default-off Files External backend used by the R50-12 single-account pilot.
It does not modify Nextcloud core, OIDC, `allow_local_remote_servers`, or the
existing `dav` backend.

## Install and default state

Copy this directory into the target Nextcloud `apps/` directory, ensure the
`files_external` app is enabled, then explicitly enable this app:

```bash
occ app:enable lab_exchange_dav
occ lab_exchange_dav:list          # [] until an explicit scope is added
```

The backend identifier is `lab-exchange-dav` and is visible to Files External
administrators only. It is inert without an allowlist entry. The app is not
enabled or installed by the DAV plan renderer; the coordinator must do that
explicitly for an isolated pilot.

## Scope interface

```bash
occ lab_exchange_dav:allow --user=<nc_uid> \
  --host-url=https://exchange-dav-<sid>.coder-u-<uuid>.svc:8443/<nc_uid> \
  --root=/<sid>
occ lab_exchange_dav:list
occ lab_exchange_dav:revoke --user=<nc_uid> \
  --host-url=https://exchange-dav-<sid>.coder-u-<uuid>.svc:8443/<nc_uid> \
  --root=/<sid>
```

Validation is exact and fail-closed:

- the Nextcloud user must also be the DAV credential user;
- the host must be HTTPS, the exact exchange service DNS name
  `exchange-dav-<32 lowercase hex>.coder-u-<uuid>.svc`, port `8443`, and path
  exactly `/<nc_uid>`;
- the root must normalize to `/<storage_id>` matching the service name;
- one scope per Nextcloud user; an identical repeat is idempotent, a different
  scope for the same user is rejected;
- malformed input, missing app commands, or certificate/scope mismatch fail the
  operation. The default empty allowlist never falls back to global access.

`lab_exchange_dav:revoke` removes only an exact matching scope; if the user has a
different scope, it reports a mismatch rather than deleting it. Deleting a Files
External mount also dispatches `StorageDeletedEvent`, which revokes the matching
scope automatically only when no remaining scoped mount can still use that user's
scope (same user, global, or a group mount). This prevents deleting an old mount
from revoking the scope of a replacement/new authorization; the controlled
removal tool still checks the trusted mount binding before deleting anything.

## Storage and request boundary

The custom backend sets the actual Nextcloud mount owner. On construction the
storage binds owner, DAV username, host, and root to the allowlist, requires
`secure=true` and `verify=true`, and throws if anything does not match. It then
wraps only the Nextcloud HTTP client used by Files External GET/PUT:

- only URI `https` + exact host + port 8443 + exact root prefix is accepted;
- `nextcloud.allow_local_address=true` is added only for that request, never
  globally; redirects are disabled; TLS verification is pinned to the instance
  certificate bundle (hostname verification remains enabled);
- proxy `no` list includes only the exact service host (preserving existing
  proxy/exclude configuration);
- PSR `sendRequest()` fails closed; the Files External DAV path uses GET/PUT.

The Sabre client used by Files External for PROPFIND/stat/move is also scoped at
construction, has redirects disabled, and receives the exact host proxy
exclusion. This is necessary because that Sabre path does not consult
Nextcloud's global local-address policy; it is never exposed for a non-allowlisted
mount.

Production must keep `allow_local_remote_servers=false`. The only test-only knob
is `W4_EXCHANGE_TEST_RESOLVE=<exact-host>:8443:127.0.0.1`, read only when it
exactly matches the active scope host/port and points at 127.0.0.1; it is used
for isolated loopback DNS. Production
must not set it. It is not an allowlist broadening or a deployment interface.

## Rollback

1. Remove the mount (`nextcloud_external.py remove` or the controlled OCC delete);
   the listener and the tool both remove the exact scope.
2. Verify `occ lab_exchange_dav:list` is `[]` and the mount is gone.
3. Optionally `occ app:disable lab_exchange_dav` and remove this app directory.
4. Leave `allow_local_remote_servers=false`; keep the exchange PVC, Documents,
   shared libraries, and Nextcloud account unchanged.
