# R34F W2 migration closure

Product `ea9d922` (supersedes R34 handoff details).

## CLI

```bash
export LAB_POLICY_DATABASE_URL='postgres://...'   # private env only
go run ./cmd/lab-policy-home-migrate migrate --owner <owner>
go run ./cmd/lab-policy-home-migrate plan    --owner <owner>
go run ./cmd/lab-policy-home-migrate begin   --owner <owner> --target /private/target.json --actor <admin> --reason "..."
# W3 copies + hands off canonical PVC, then:
go run ./cmd/lab-policy-home-migrate switch  --owner <owner> --target /private/target.json --actor <admin> --reason "..."
go run ./cmd/lab-policy-home-migrate status  --owner <owner>
go run ./cmd/lab-policy-home-migrate abort   --owner <owner> --actor <admin> --reason "..."
```

- `plan`/`status` use `OpenReadOnly`: **never create/migrate tables**. `migrate` is the one
  explicit schema step; without schema, plan/status fail (no automatic 35-table creation).
- `begin` target claim MUST equal `home-<owner32>` (`model.HomeClaim(owner)`), desired bytes
  MUST equal the current registered hard limit. Wrong owner claim/capacity rejected before write.
- `begin` writes audit `home.migration.begin`; `switch` writes `home.migration.switch` and
  creates one PENDING `storage_tasks` provision task for the owner (target quota), sets
  `homes.provision_task_id`, clears old project/backup evidence, keeps UID/GID/hard limit.
  Runtime can claim it via `ClaimStorageTaskKind(...,"longhorn",...)`; switch never writes READY.
- `abort` writes `home.migration.abort`; COPYING cancels; SWITCHED before READY restores old
  Home if canonical PVC restore is complete; after READY 409. CANCELLED can be re-begun.
- Old non-audited wrappers remain for existing callers/tests; CLI uses audited methods.

## Status JSON (W3 adapter)

```json
{"owner_id":"uuid","workspace_id":null,"home_claim":"home-<uuid32>",
 "state":"COPYING|SWITCHED|CANCELLED","writes_blocked":true,
 "epoch":2,"target":{...},"old_home":{...},"note":"...",
 "switched_at":null,"updated_at":"...","migration":{...}}
```

`workspace_id` is null because migration is owner-scoped; W3 must key on `owner_id`. `epoch`
is revision for restart/replay fencing; `writes_blocked` true only in COPYING.

## Deployment order

The admission gate (`home_migrations` COPYING -> `HOME_NOT_READY`) only exists in this Policy
version. Prepare schema 27 and deploy this Policy **before** `begin`; running the CLI against the
old production Policy does not block new workspace writes during the migration window.
