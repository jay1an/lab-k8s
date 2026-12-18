# R49 account/storage binding contract

`registry.py` is an offline, SQLite-backed implementation of the R49 binding
contract. It is intentionally independent of Lab/Coder/Nextcloud and accepts
only synthetic trusted evidence.

## Contract

A binding is emitted as exactly:

```json
{"storage_id":"<32 lowercase hex>","coder_uuid":"<Coder UUID>","nc_uid":"<Nextcloud UID>","posix_uid":1001,"enabled":true,"generation":1}
```

No filesystem path, credential, token, display name, login or email is emitted.
`records` also provide W1/W3 a minimal revocation plan:
`{"storage_id":...,"generation":...,"workspaces":[...],"action":"unmount"}`.

## Trust model

* `issuer + subject` is the OIDC identity key; `coder_uuid`, `nc_uid`,
  `posix_uid` and `storage_id` are separate durable identifiers with unique
  constraints.
* Only an attester listed in `Registry(..., trusted_attesters)` may register or
  change a binding.
* Display name, login and email are ignored for lookup/correlation.
* Different client subject strings are not directly linked. An explicit
  `SubjectLinkEvidence` from a trusted attester is required; nickname/email
  inference is impossible in this API.
* Missing/inactive/removed-group identities are rejected. Group removal,
  disablement and revocation increment generation and disable workspace
  authorization immediately.
* Authorization grants are replay-sensitive: `validate_authorization` denies a
  grant after generation change/revocation, even if the client still holds it.
* Registration runs in `BEGIN IMMEDIATE` with SQLite UNIQUE constraints and is
  safe for concurrent duplicate calls (exact duplicate is idempotent).

## Commands

```bash
cd deploy/coder-candidate/r49/identity
python3 -IB -m unittest discover -s tests -v
```

No production account, database, NAS or credential is accessed by this
package. Real integration must replace synthetic evidence with trusted
adapters owned by W1/W3 and verified by the coordinator.
