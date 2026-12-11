# R42 identity retirement patches

Do not apply until W1/W3 confirm both active templates, the new versions and
`blush-mollusk-13` have moved off the old Coder/IdP hosts and `lab-coder-ca`.
Read-only current state: Coder deployment has old `hostAliases`, `SSL_CERT_FILE=
/etc/lab-candidate/ca-bundle.pem`, and `candidate-ca` volume/mount. Keycloak
`coder` client has old+new login callbacks, old logout URI and old webOrigin.

## Phase 1 (after gate)

1. Keycloak: GET `/admin/realms/lab-candidate/clients?clientId=coder`, then PUT
   the one client with `redirectUris`, `webOrigins`, `attributes` from
   `keycloak-coder-desired.json`. Preserve id/clientId/publicClient/enabled/
   protocol/secret and all other fields. No Keycloak restart.
2. Coder: apply `coder-retire-legacy.patch.json` (JSON patch, tests included),
   then `kubectl -n lab-coder-official rollout status deploy/coder --timeout=125s`.
3. Leave ConfigMap `candidate-ca` in place this phase; remove only after Coder
   Pod no longer mounts it and W1 confirms no workspace recreation needs it.

After the gateway retirement is verified, set `LAB_POLICY_ALLOWED_ORIGINS` on
`lab-policy/lab-policy` to `https://coder.lab.apple1ab.site`. Verify an
authenticated `GET /api/v2/lab/platform/me` with the public Origin returns 200
and with the retired Origin returns 403 with `origin_not_allowed`. Record the
prior value before changing it so the Policy setting can be restored separately.

## Verify

- OIDC discovery issuer: `https://idp.lab.apple1ab.site/realms/lab-candidate`.
- New login callback returns 307 to new IdP, auth page 200.
- Old callback rejected by Keycloak (400 invalid redirect_uri); old Coder host
  no longer resolves from Coder Pod.
- Coder OIDC discovery/token/logout use system CA (no `SSL_CERT_FILE` override).
- `/healthz`, `/users/me`, `/lab/me` same identity after re-login; logout back
  to `https://coder.lab.apple1ab.site/lab/signed-out`.
- Startup logs must not mention `idp-candidate`/`coder-candidate`.

## Rollback

Keycloak PUT `keycloak-coder-rollback.json`; Coder apply
`coder-rollback-legacy.patch.json`; wait for Recreate rollout. Restore the
existing `candidate-ca` ConfigMap if it was deleted. Re-run discovery, new
callback and login. Coder Deployment is single-replica Recreate: expect a short
Coder HTTP outage; existing workspaces/Pods are not restarted by this patch.

## Not changed

No realm, users, roles, sessions, client secret, DB, PVC, quota, storage or
auto-stop changes. `lab-coder-ca` in workspace namespaces is W1/W3 scope.
