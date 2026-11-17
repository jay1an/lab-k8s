# R14F legacy pending upgrade

`migrations/0007_legacy_pending_actual_quota.sql` runs after R14 `0006` and clears
`homes.hard_limit_bytes` **only** when all of these are true:

- `status='PROVISIONING'`;
- `hard_limit_bytes IS NOT NULL`;
- empty `volume_name`, and `uid/gid/project_id` all NULL;
- `enforce` empty/NULL or not one of the accepted quota mechanisms;
- an open `PENDING|LEASED` `storage_tasks` row exists for that account with
  `operation=provision`.

This is the pre-R14 shape where `RequestHomeProvision` copied the target budget into
the actual-quota column before any executor evidence. The migration changes only
`hard_limit_bytes` and `updated_at`: budget targets, task IDs/targets/leases/attempts,
identity/volume fields and receipts are preserved.

A READY home or an in-flight resize has a volume/UID/GID/project and a known
enforcement value, so it does not match and keeps its confirmed hard limit. A legacy
row after cleanup still has its pending task; saving a new target updates that
`provision` task and never creates a resize task.

## Verification

- central `TestCoordinatorUpgradeLegacyPendingDoesNotClaimActualQuota` passes:
  configured=false, hard_limit null, budget/task target 100GiB and task ID retained;
- `TestR14FUpgradeKeepsActualHomeInAdjustment`: confirmed 10GiB actual, volume and
  UID/project, resize task; after re-running migrations, hard limit/task/identity
  remain and configured=true;
- `TestR14FLegacyPendingTargetUpdatesProvisionNotResize`: after cleanup, changing the
  target updates the existing provision task and leaves hard_limit null.

## Rollback

The cleanup is one-way for the erroneous legacy value; it cannot be distinguished
from a real quota after the update. Take a DB backup before running 0007 if the old
value must be retained for audit. Do **not** drop the `0006` columns on rollback:
old binaries ignore them and resize history/receipts must remain. Re-running 0007
does not clear a confirmed home (volume/identity/enforce conditions fail).
