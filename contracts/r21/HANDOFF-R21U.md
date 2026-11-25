# R21U W2 handoff: Runtime desired terminal-instance filter

Product ref `a9e2d56`. No new fields/version; W3 can consume existing desired JSON.

Runtime `/internal/v1/runtime/desired-state` now uses a Runtime-only workspace view:

- Latest binding per workspace by `spec_revision`;
- excludes a workspace **only if that binding's exact `reservation_id` row is
  `RELEASED` or `EXPIRED`**;
- `RESERVED` (even if `expires_at` is past) and `COMMITTED` remain;
- missing reservation relation is not hidden (no guess by name/time/latest);
- user/Namespace/Home/SSD projections unchanged; public historical `workspaceViews` helper
  unchanged;
- `RecordObservations` fencing unchanged: stale/inactive/wrong-owner observations still
  rejected, and no binding/reservation/history is deleted.

W3 may keep its existing generation fencing; no new field dependency.
