# R34J migration admin source (W2)

Product `635c2c5`.

- `PlanHomeMigration.is_admin` now uses `Store.IsAdmin` / `platform_admins`; the legacy
  `subjects.is_admin` column is not consulted.
- CLI `begin|switch|abort` parse `--actor` (default owner) and call `Store.IsAdmin` before
  any Home/migration operation. Non-admin actor -> non-zero, no begin/switch/abort state or
  task/audit change. `plan|status` remain read-only and do not require admin.
- The validated actor continues to be passed to the audited Store methods for audit events.
- The CLI is a controlled DSN-holding admin entry; this does not claim defense against a
  process already holding raw database write credentials.
